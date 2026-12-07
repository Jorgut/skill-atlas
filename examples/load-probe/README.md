# Automatic instruction loading probe

`build_probe.py` creates a disposable repository that distinguishes automatic
instruction loading from a filesystem search. `AGENTS.md` and `CLAUDE.md` carry
different tokens; an unreferenced file carries a third. A tool that answers with
the `AGENTS.md` token without reading files loaded that entry; the hidden token
means it searched.

```bash
python3 examples/load-probe/build_probe.py --target /tmp/sa-load-probe
cd /tmp/sa-load-probe
cat PROBE.txt
```

The first run and its limits are recorded in
[docs/load-probe-2026-12-07.md](../../docs/load-probe-2026-12-07.md). Repeat three
times per tool before updating the matrix.
