"""Automated tests never call live providers. The macroeconomic index and GDELT are off unless a test mocks them, and the autoencoder is trained only by the tests that check it."""
import os

os.environ.setdefault("AVENTRA_MACRO", "0")
os.environ.setdefault("AVENTRA_GDELT", "off")
os.environ.setdefault("AVENTRA_VAE", "0")
