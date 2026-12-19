import io, sys, pathlib, zstandard
for f in sys.argv[1:]:
    p = pathlib.Path(f)
    try:
        n = sum(1 for _ in io.BufferedReader(zstandard.ZstdDecompressor().stream_reader(open(p, "rb")))) - 1
    except zstandard.ZstdError:
        n = "unreadable"
    print(f"   {p.name:<36} {p.stat().st_size:>7} bytes {n:>7} rows")
