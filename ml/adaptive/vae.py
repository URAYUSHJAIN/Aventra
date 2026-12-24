"""Variational autoencoder of the behaviour vector: how badly does a model of earlier days reproduce this day?

Encoder d -> 16 tanh -> mean and log-variance of a 2-dimensional latent Gaussian; reparameterised sample; decoder 2 -> 16 tanh -> d.
Loss: squared error summed over the dimensions + beta * KL(q || N(0, I)). PyTorch is needed for training only. The fitted weights are
plain numpy arrays and scoring uses the latent mean, so it is deterministic and a stored model needs no PyTorch.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ml import config


class InsufficientVaeData(ValueError):
    pass


@dataclass
class VaeModel:
    features: list[str]
    parameters: dict
    weights: dict[str, np.ndarray]
    n_train: int
    seed: int
    training: dict = field(default_factory=dict)      # final reconstruction and KL terms per row
    kind: str = "vae"

    def _input(self, u: np.ndarray) -> np.ndarray:
        return np.clip(np.asarray(u, dtype=float), -config.BASELINE_CLIP, config.BASELINE_CLIP) / self.parameters["input_scale"]

    def encode(self, u: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        w = self.weights
        h = np.tanh(self._input(u) @ w["encoder_w"].T + w["encoder_b"])
        return h @ w["mean_w"].T + w["mean_b"], np.clip(h @ w["logvar_w"].T + w["logvar_b"], -6.0, 4.0)

    def errors(self, u: np.ndarray) -> np.ndarray:
        """Mean squared reconstruction error per row; a row with a missing value stays missing."""
        w = self.weights
        z, _ = self.encode(u)
        reconstruction = np.tanh(z @ w["decoder_w"].T + w["decoder_b"]) @ w["output_w"].T + w["output_b"]
        return ((reconstruction - self._input(u)) ** 2).mean(axis=1)

    def metadata(self) -> dict:
        return {"model": self.kind, "features": self.features, "n_train": self.n_train, "parameters": dict(self.parameters), "training": self.training}


def fit_vae(train: np.ndarray, features: list[str], params: dict | None = None, seed: int = config.RANDOM_SEED) -> VaeModel:
    """train: complete behaviour vectors of past days only."""
    params = {**config.VAE_PARAMS, **(params or {})}
    if len(train) < params["min_rows"]:
        raise InsufficientVaeData(f"The autoencoder needs at least {params['min_rows']} complete earlier days; got {len(train)}.")
    import torch
    from torch import nn

    model = VaeModel(list(features), params, {}, int(len(train)), seed)
    d, hidden, latent = train.shape[1], params["hidden"], params["latent"]
    with torch.random.fork_rng(devices=[]):          # the process-wide random state (FinBERT, MiniLM) stays untouched
        torch.manual_seed(seed)
        x = torch.tensor(model._input(train), dtype=torch.float32)
        layers = {"encoder": nn.Linear(d, hidden), "mean": nn.Linear(hidden, latent), "logvar": nn.Linear(hidden, latent),
                  "decoder": nn.Linear(latent, hidden), "output": nn.Linear(hidden, d)}
        optimiser = torch.optim.Adam([p for layer in layers.values() for p in layer.parameters()], lr=params["lr"])

        def losses(batch):
            h = torch.tanh(layers["encoder"](batch))
            mean, logvar = layers["mean"](h), layers["logvar"](h).clamp(-6.0, 4.0)
            z = mean + torch.randn_like(mean) * torch.exp(0.5 * logvar)
            reconstruction = layers["output"](torch.tanh(layers["decoder"](z)))
            kl = -0.5 * (1 + logvar - mean ** 2 - logvar.exp()).sum(dim=1)
            return ((reconstruction - batch) ** 2).sum(dim=1).mean(), kl.mean()

        for _ in range(params["epochs"]):
            for batch in torch.split(x[torch.randperm(len(x))], params["batch"]):
                squared, kl = losses(batch)
                optimiser.zero_grad()
                (squared + params["beta"] * kl).backward()
                optimiser.step()
        with torch.no_grad():
            squared, kl = losses(x)
    model.training = {"reconstruction": round(float(squared), 6), "kl": round(float(kl), 6)}
    for name, layer in layers.items():
        model.weights[f"{name}_w"], model.weights[f"{name}_b"] = (p.detach().numpy().astype(float).copy() for p in (layer.weight, layer.bias))
    if not all(np.isfinite(w).all() for w in model.weights.values()):
        raise ArithmeticError("autoencoder training diverged")
    return model
