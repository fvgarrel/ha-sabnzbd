"""Constants for the SABnzbd integration tests."""

from homeassistant.const import CONF_API_KEY, CONF_URL, CONF_VERIFY_SSL

# The URL of the server that the mocked client reports. Entries save it
# instead of the input.
SERVER_URL = "http://sabnzbd.example.com:8080/"

USER_INPUT_ONE = {
    CONF_URL: "http://sabnzbd.example.com:8080",
    CONF_API_KEY: "0123456789abcdef0123456789abcdef",
    CONF_VERIFY_SSL: True,
}

USER_INPUT_TWO = {
    CONF_URL: "https://nas.example.org/sabnzbd",
    CONF_API_KEY: "fedcba9876543210fedcba9876543210",
    CONF_VERIFY_SSL: False,
}

USER_INPUT_REAUTH = {CONF_API_KEY: "00112233445566778899aabbccddeeff"}
