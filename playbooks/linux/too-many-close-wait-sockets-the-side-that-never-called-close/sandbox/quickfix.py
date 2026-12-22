def serve(conn, handle):
    """Read until the peer closes, then close the socket however the loop ends."""
    try:
        while chunk := conn.recv(65536):
            handle(chunk)
    finally:
        conn.close()
