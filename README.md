# techbobby-playbooks

Lab scripts and runbooks for the failure write-ups at [techbobby.com](https://techbobby.com).

Each entry takes one failure and keeps it small: the exact error, the smallest
reproduction, the root cause, and the fix. Where a fix depends on a version, a
kernel setting, or a timeout default, the value is written down next to the fix
so the reproduction still means something a year later.

Most labs are Python 3.11+ on Linux and use nothing outside the standard
library. The ones that spawn processes or open sockets are meant for a
throwaway machine, and say so at the top of their notes.

```
cd <slug>
python3 repro.py
```

## Corrections

If a reproduction does not fail the way its notes say, open an issue with the
kernel and Python version you ran. A lab that stopped reproducing is a bug in
the lab, and it gets fixed.

## License

MIT. See [LICENSE](LICENSE).
