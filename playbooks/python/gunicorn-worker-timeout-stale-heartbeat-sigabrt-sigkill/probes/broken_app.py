"""A WSGI app whose import raises, to record what the arbiter logs when a worker cannot boot."""
raise ImportError("instant client missing: probes.broken_app refuses to import")
