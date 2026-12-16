"""Constants for the SABnzbd client."""

from typing import Final

DEFAULT_TIMEOUT: Final = 10.0

# Oldest SABnzbd version the client supports.
MIN_VERSION: Final = (4, 0, 0)

# SABnzbd reports sizes and speeds in binary units.
KIBI: Final = 1024
MEBI: Final = 1024**2
GIBI: Final = 1024**3

# Reasons SABnzbd sends with an HTTP 403 for the API key. It only sends a
# reason if the "API warnings" option is enabled, which is the default.
DETAIL_API_KEY_INCORRECT: Final = "API Key Incorrect"
DETAIL_API_KEY_REQUIRED: Final = "API Key Required"

# Results of the auth mode for the key it is given.
AUTH_API_KEY: Final = "apikey"
AUTH_NZB_KEY: Final = "nzbkey"
