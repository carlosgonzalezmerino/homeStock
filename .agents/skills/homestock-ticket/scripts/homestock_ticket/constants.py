"""Named constants for the HomeStock receipt import workflow."""

DEFAULT_API_URL = "http://127.0.0.1:8100"
API_URL_ENV_VAR = "HOMESTOCK_API_URL"
DEFAULT_TIMEOUT_SECONDS = 10

SOURCE_HEADER_NAME = "X-HomeStock-Source"
SOURCE_TICKET = "ticket"
REASON_PURCHASE = "purchase"

CUSTOM_EAN_PREFIX = "CUSTOM-"
CUSTOM_EAN_LENGTH = 8
CUSTOM_EAN_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"

DEFAULT_LOCATION = "pantry"
FREEZER_LOCATION = "freezer"
VALID_LOCATIONS = frozenset({DEFAULT_LOCATION, FREEZER_LOCATION})

DEFAULT_THRESHOLD = 0.0
DEFAULT_UNIT = "units"
DEFAULT_MULTIPLIER = 1.0
WILDCARD_STORE = "*"
QUANTITY_DECIMALS = 2

EXACT_MATCH_THRESHOLD = 0.85
AMBIGUOUS_MATCH_THRESHOLD = 0.42
SUBSET_TOKEN_MIN_OVERLAP = 2
MAX_CANDIDATES = 5
SEARCH_QUERY_MAX_TERMS = 3

MULTIPACK_BEVERAGE_PRICE_THRESHOLD = 4.50
MULTIPACK_CANNED_PRICE_THRESHOLD = 3.50
MULTIPACK_GENERIC_PRICE_THRESHOLD = 9.00
PRICE_SPLIT_RATIO = 2.0

OPENFOODFACTS_PRODUCT_URL = (
    "https://world.openfoodfacts.org/api/v2/product/{ean}.json"
    "?fields=product_name,brands,quantity,image_url,nutriments"
)
OPENFOODFACTS_TIMEOUT_SECONDS = 5

STATUS_MATCHED = "matched"
STATUS_AMBIGUOUS = "ambiguous"
STATUS_NEW = "new"
STATUS_IGNORED = "ignored"

ACTION_MAP = "map"
ACTION_IGNORE = "ignore"
ACTION_UPDATE = "update"
ACTION_CREATE = "create"

HTTP_OK = 200
HTTP_CREATED = 201
HTTP_NO_CONTENT = 204
HTTP_NOT_FOUND = 404

STOP_WORDS = frozenset(
    {
        "a",
        "al",
        "con",
        "de",
        "del",
        "el",
        "en",
        "extra",
        "la",
        "las",
        "los",
        "para",
        "sabor",
        "sin",
        "y",
    }
)

BRAND_NOISE_WORDS = frozenset(
    {
        "ahorramas",
        "hacendado",
        "mercadona",
    }
)

NON_FOOD_KEYWORDS = (
    "ambientador",
    "ausonia",
    "bayeta",
    "bolsa",
    "bosque verde",
    "champu",
    "colhogar",
    "compresa",
    "coste de preparacion",
    "deliplus",
    "dentifrico",
    "desodorante",
    "detergente",
    "estropajo",
    "fairy",
    "friegasuelos",
    "gastos de envio",
    "gel de bano",
    "gel ducha",
    "lavavajillas",
    "lejia",
    "limpiador",
    "micolor",
    "papel cocina",
    "papel higienico",
    "pasta de dientes",
    "scottex",
    "servilleta",
    "suavizante",
    "tampon",
    "tarifa de servicio",
)

FREEZER_KEYWORDS = (
    "bacalao",
    "burger",
    "carne picada",
    "carrillada",
    "congelad",
    "contramuslo",
    "gamba",
    "hamburguesa",
    "helado",
    "langostino",
    "merluza",
    "muslo",
    "pechuga de pollo",
    "salmon",
    "ultracongelad",
)

MULTIPACK_KEYWORDS = (
    "bandeja",
    "caja",
    "estuche",
    "lote",
    "pack",
)

MULTIPACK_BEVERAGE_KEYWORDS = (
    "agua",
    "aquarius",
    "bebida",
    "cerveza",
    "coca cola",
    "coca-cola",
    "leche",
    "refresco",
    "tonica",
    "zumo",
)

MULTIPACK_CANNED_KEYWORDS = (
    "atun",
    "berberecho",
    "mejillon",
    "sardinilla",
)

MULTIPACK_EGG_KEYWORD = "huevos"

KNOWN_BRANDS = (
    "armando",
    "asturiana",
    "brillante",
    "campofrío",
    "campofrio",
    "coca cola",
    "danone",
    "el pozo",
    "enervit",
    "gallina blanca",
    "hacendado",
    "mahou",
    "nestle",
    "polasal",
    "puleva",
    "sos",
)
