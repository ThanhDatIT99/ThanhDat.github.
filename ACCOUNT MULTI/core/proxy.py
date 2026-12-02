import re

PROXY = re.compile(r"(\[[0-9a-fA-F:]+\]|[A-Za-z0-9._-]+):([0-9]{1,5})(?::([^:\s]+):(.+))?")


def proxy_endpoint(value):
    if not value.strip():
        return ""
    match = PROXY.fullmatch(value.strip())
    if not match or not 1 <= int(match[2]) <= 65535:
        raise ValueError("Proxy phải có dạng host:port hoặc host:port:user:pass.")
    # Chrome prompts for proxy credentials. Only the endpoint belongs on its command line.
    return f"http://{match[1]}:{match[2]}"
