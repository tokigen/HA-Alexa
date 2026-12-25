#!/command/with-contenv bashio
# Starts the bridge proxy.
#
# Home Assistant add-on mode: Supervisor writes options to
# /data/options.json; Bashio reads them and exports the environment the
# proxy expects, and materializes webhooks_json to a config file.
#
# Standalone Docker mode (docker compose): no options file exists, so the
# environment already present in the container (.env via compose) is used.

set -o pipefail

if [ -f /data/options.json ]; then
    bashio::log.info "Reading add-on options from Supervisor"

    if ! bashio::config.has_value 'hmac_secret'; then
        bashio::log.error "Option 'hmac_secret' is required (at least 32 characters)"
        exit 1
    fi
    hmac_secret=$(bashio::config 'hmac_secret')
    if [ "${#hmac_secret}" -lt 32 ]; then
        bashio::log.error "Option 'hmac_secret' must be at least 32 characters"
        exit 1
    fi

    ha_token=""
    if bashio::config.has_value 'ha_token'; then
        ha_token=$(bashio::config 'ha_token')
    fi

    webhooks_json="{}"
    if bashio::config.has_value 'webhooks_json'; then
        webhooks_json=$(bashio::config 'webhooks_json')
    fi

    export BRIDGE_HMAC_SECRET="${hmac_secret}"
    export HA_BASE_URL="$(bashio::config 'ha_base_url')"
    export HA_TOKEN="${ha_token}"
    export WEBHOOK_CONFIG_PATH="/app/config/webhooks.json"

    mkdir -p /app/config
    printf '%s' "${webhooks_json}" > /app/config/webhooks.json
    if ! python3 -m json.tool /app/config/webhooks.json > /dev/null; then
        bashio::log.error "Option 'webhooks_json' is not valid JSON"
        exit 1
    fi
else
    bashio::log.info "No add-on options found; using environment configuration"
    export WEBHOOK_CONFIG_PATH="${WEBHOOK_CONFIG_PATH:-/app/config/webhooks.json}"
fi

exec python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8080 --no-access-log
