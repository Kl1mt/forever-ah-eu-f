"""A day file cut short is not always an error: zstandard's stream reader hands back what it
could decode and then reports the end. Same reading code as backup._load_day."""
import io, zstandard
rows = b"house_id,sku_id,day\n" + b"".join(b"111,%d,2026-12-18\n" % i for i in range(200000))
blob = zstandard.ZstdCompressor(level=6).compress(rows)
for keep in (len(blob), len(blob) // 2, 10):
    r = io.BufferedReader(zstandard.ZstdDecompressor().stream_reader(io.BytesIO(blob[:keep])))
    try:
        data = r.read()
        print(f"{keep:>7} of {len(blob)} bytes kept: no error, {data.count(b'\n')} lines, ends on a line end: {data.endswith(b'\n') or not data}")
    except zstandard.ZstdError as e:
        print(f"{keep:>7} bytes kept: error {e}")
