import subprocess

from commands import (
    try_handle_local_command,
    get_current_datetime,
    get_battery_status,
    get_cpu_status
)
from applications import resolve_application, launch_application
from cloud import get_cloud_response
from protocols import get_current_protocol, get_protocol_instruction


def route_request(text, announce=print, history=None, filesystem_context=None):
    """
    1. Try predefined local commands.
    2. Send unknown requests to the cloud.
    3. Validate cloud-requested application launches locally.
    """

    local_response = try_handle_local_command(
        text, filesystem_context=filesystem_context
    )

    if local_response is not None:
        return {
            "type": "local",
            "response": local_response
        }

    try:
        connectivity = subprocess.run(
            ["nmcli", "-t", "-f", "CONNECTIVITY", "general"],
            capture_output=True,
            text=True,
            timeout=3
        )
        if connectivity.returncode == 0:
            state = connectivity.stdout.strip().lower()
            if state != "full":
                return {
                    "type": "local",
                    "response": (
                        "I'm unable to reach cloud services because "
                        "there is no full internet connection, sir."
                    )
                }
    except (subprocess.TimeoutExpired, OSError):
        pass

    cloud_result = get_cloud_response(
        text,
        announce=announce,
        history=history,
        protocol_instruction=get_protocol_instruction(
            get_current_protocol()
        )
    )

    if not cloud_result["ok"]:
        failures = cloud_result.get("failures", [])
        reasons = [f["reason"].lower() for f in failures]

        if not failures:
            message = "My cloud services are not configured."

        elif any("cloudflare security" in r for r in reasons):
            message = "A cloud provider's security system blocked my request."

        elif any("authentication credentials" in r for r in reasons):
            message = "My cloud authentication was rejected."

        elif any("denied access" in r for r in reasons):
            message = "My cloud provider denied access to the requested resource."

        elif any("model or endpoint not found" in r for r in reasons):
            message = "My configured cloud model or endpoint could not be found."

        elif any("rate limit" in r for r in reasons):
            message = "My cloud services are receiving too many requests. Please try again shortly."

        elif any("network connection failed" in r or "timed out" in r for r in reasons):
            message = "I cannot reach my cloud services. Please check your internet connection."

        elif any("server error" in r for r in reasons):
            message = "My cloud services are experiencing technical difficulties."

        elif any("invalid response" in r or "no candidates" in r
                 or "blocked the prompt" in r or "no content" in r
                 for r in reasons):
            message = "My cloud provider returned an unusable response."

        else:
            message = "I couldn't process that request because of a cloud configuration or response error."

        return {
            "type": "error",
            "response": message,
            "failures": failures
        }

    result = cloud_result["result"]

    if result["kind"] == "answer":
        return {
            "type": "cloud",
            "provider": cloud_result["provider"],
            "response": result["response"]
        }

    if result["kind"] == "system_action":
        allowed_actions = {
            "datetime_status": get_current_datetime,
            "battery_status": get_battery_status,
            "cpu_status": get_cpu_status
        }

        handler = allowed_actions.get(result.get("action"))

        if handler is None:
            return {
                "type": "error",
                "response": "That system action is not permitted."
            }

        try:
            return {
                "type": "local",
                "response": handler()
            }
        except Exception:
            return {
                "type": "error",
                "response": "I couldn't retrieve that system information."
            }

    if result["kind"] == "launch_application":
        application = resolve_application(result["application"])

        if application is None:
            return {
                "type": "local",
                "response": (
                    "I couldn't find "
                    + result["application"]
                    + " among your installed applications."
                )
            }

        return {
            "type": "local",
            "response": launch_application(application)
        }

    return {
        "type": "error",
        "response": "I couldn't understand the cloud response."
    }


def main():
    tests = [
        "What is my system status?",
        "Explain quantum computing",
        "Open Firefox",
        "Open fire fox",
        "Open go dot"
    ]

    for text in tests:
        result = route_request(text)

        print(f"\nInput: {text}")
        print(f"Route: {result['type']}")
        print(f"Response: {result['response']}")


if __name__ == "__main__":
    main()
