"""Company families from the GLEIF register: search, one company with its parents and subsidiaries, company of a share."""
import logging

from flask import Blueprint, request

from backend.services import company_service
from backend.utils.responses import ApiError, fail, ok, require_instrument_id
from ml.companies import gleif
from ml.providers.base import ProviderError

company_api = Blueprint("companies", __name__)
logger = logging.getLogger(__name__)
MIN_QUERY, MAX_QUERY = 2, 100


@company_api.errorhandler(company_service.CompanyNotFound)
def company_not_found(error):
    return fail(str(error), 404, "COMPANY_NOT_FOUND")


@company_api.errorhandler(company_service.InstrumentNotFound)
def instrument_not_found(error):
    return fail(str(error), 404, "INSTRUMENT_NOT_FOUND")


@company_api.errorhandler(ProviderError)
def register_unavailable(error: ProviderError):
    logger.warning("GLEIF failure without a stored copy: %s", error)
    return fail("The company register (GLEIF) cannot be reached right now, and there is no stored copy. Please try again later.", 503, error.code)


@company_api.get("/companies/search")
def search():
    query = " ".join((request.args.get("q") or "").split())
    if not MIN_QUERY <= len(query) <= MAX_QUERY:
        raise ApiError(f"Search query must be {MIN_QUERY}–{MAX_QUERY} characters.", 400)
    if not query.isprintable():
        raise ApiError("The search query contains characters that cannot be searched.", 400)
    return ok(company_service.search(query))


@company_api.get("/companies/by-instrument/<instrument_id>")
def by_instrument(instrument_id: str):
    return ok(company_service.by_instrument(require_instrument_id(instrument_id)))


@company_api.get("/companies/<lei>")
def detail(lei: str):
    code = lei.strip().upper()
    if not gleif.is_valid_lei(code):
        raise ApiError("This is not a valid LEI: 20 characters with correct check digits are expected.", 400, "INVALID_LEI")
    return ok(company_service.family(code))
