from headroom import evaluate_all, wire_sizes

cookie = "session=" + "x" * 8200
sizes = wire_sizes("GET", "/", [("Host", "api.example.com"), ("Cookie", cookie)])
for result in evaluate_all(sizes):
    code = result["code"] or "ok"
    if result["ok"] is None:
        code = f"maybe {code}"
    print(result["profile"], code, result["dimension"] or "")
