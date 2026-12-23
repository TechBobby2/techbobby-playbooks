from jsonfail import describe

def load_json(response, log):
    try:
        return response.json()
    except ValueError as exc:  # JSONDecodeError and UnicodeDecodeError are both ValueErrors
        log.warning("response.json() failed: %s", describe(
            response.content, status=response.status_code,
            content_type=response.headers.get("content-type"), error=exc))
        raise
