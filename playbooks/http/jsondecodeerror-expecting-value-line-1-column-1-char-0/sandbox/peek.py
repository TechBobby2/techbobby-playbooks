def peek(r):
    print(r.status_code, r.headers.get("content-type"), len(r.content), "bytes")
    print(r.content[:100])
