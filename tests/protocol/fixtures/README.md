# Handshake regression fixtures

`handshake_20261111.json` is an exact extraction from the user-supplied
`tdxpy-handshake-20261111/probe.json`, SHA-256
`414a9b61464379242cb3ae8980653dd0ef6745d38652b4066b97f361d19266f0`.
The archive supplied for this investigation has SHA-256
`0909cce6956537dec96417b7892f15f4b75b6a59bdf2390de7dbcc82d7d15145`.
All 14 entries of its `SHA256SUMS.json` were checked before extraction.

Capture window: 2026-11-11 00:43:22.413279–00:43:25.902814 Asia/Shanghai.
The capture was made on Windows/Anaconda Python 3.11.14 with the **xungeer
forks**, mootdx 0.11.9 at `7d482a84d4b42b16c0f81c38d6f613452dd010c3`
and tdxpy 0.2.9 at `53111f8df4dc3a27555e609f675b5d815cfb5a59`,
pytdx 1.72 and pandas 2.1.4. These version numbers do not identify unrelated
same-named distributions.

The JSON preserves 36 unique parser/category/request/response combinations
and all 97 source occurrences (case and event indices, node, handshake
strategy, repeat and timestamps). It includes healthy daily and minute
index bars, the original three-security quotes, all distinct handshake
responses, the two-byte `20 03` bar response and zero-record quote responses.
The original decoded records and exception descriptions are evidence, not
rewritten expected outcomes. Current tests intentionally expect a structured
response error where the historical decoder raised `struct.error`.

**Capture layer:** `response_hex` is the input to `parseResponse`, after the
original transport decompressed the body. It excludes the TCP header and
compressed wire bytes; this is neither a pcap nor proof of frame-header
semantics. `request_hex` is the original outgoing application request.

Healthy values are retained at full recorded precision. Regressions compare
all fields, including OHLC, datetime, volume and amount, with the original
old-command decoder output. Quote coverage includes Shanghai stock 600000,
Shanghai ETF 510300 (three-decimal quote prices) and Beijing stock 920000.
Bars here cover Shenzhen index 399317. This fixture does not prove stock/ETF
bar units, all markets, current server data, or the correctness of a new
protocol. No new wire command or unit conversion is introduced by these tests.

`20 03` consists of two hexadecimal bytes; interpreted as a little-endian
record count it is 800, but the body contains no records. Its official status
meaning is unknown. A zero-count quote body is structurally legal and is
therefore kept as an empty result; it cannot on its own distinguish no data
from a server limiting a particular session's market-data capabilities.
The explicit mismatch text occurs only in one node's third-step response;
other nodes' different replies must not be given the same interpretation.

All hosts in this fixture are public market-data servers. Tests only replay
bytes locally and never connect to them. The capture covers one machine and
one short time window, not cross-network, cross-platform or long-term
reliability. Synthetic malformed variants in the tests are explicitly derived
from these fixtures; they are not represented as captured responses.

## Independent macOS captures

`wire_capture_20261111.json` and `wire_supplement_20261111.json` are verbatim
copies of the independent, bounded rerun's capture files. Their SHA-256 values
are respectively:

- `wire_capture_20261111.json`: `78854e4dceb046699d7e6b89854d9f0c5523303e0fedac2d1b0faa9a8643c13d`
- `wire_supplement_20261111.json`: `1ecb6c906d469d4513e96908bae79311902599085e6a4037601df0bef9224ac0`.

Their own top-level timestamps delimit the actual capture windows. Capture
occurs at Python `socket.send`/`socket.recv` before header parsing and zlib
decompression, with a separate copy of the decompressed parser input. These
are complete application response frames, not packet-level pcap files.
They use the same installed 0.2.9/0.11.9 fork commits described above, on
macOS arm64 with Python 3.12.13 and pandas 3.0.3. The first capture includes
48 responses from the same three public nodes, adding Shenzhen stock 000001,
Shanghai stock 600000, ETF 510300, Beijing stock 920000 day/minute bars and
ETF corporate actions. The supplement contains independent one-record pages,
a zero-record index page and genuine 11-byte empty index corporate actions.

The target library revision `c8390ab` (tdxpy 0.3.0) already changed
`get_volume(0)` from the old decoder's `5.877471754111438e-39` to `0.0`.
Tests preserve the historical decoded JSON and explicitly account for this
pre-existing zero-value correction. All other captured values are compared
exactly; this is not a unit conversion introduced by the handshake repair.


## Extended-market application frames

`extended_baseline_wire_20261111.json` is a verbatim copy of the independent
capture from the unmodified installed tdxpy 0.2.9 fork, commit
`53111f8df4dc3a27555e609f675b5d815cfb5a59` (mootdx 0.11.9 at the matching
historical fork commit). SHA-256:
`2cbcce4f00847fff937983b95b58c4a1fc5f2a8bf625031bc0333eec7ffb723d`.

It was captured at the application socket send/receive boundary on macOS arm64,
Python 3.12.13 / pandas 3.0.3, from `120.195.71.160:7721`, during
2026-11-11 01:27:17.829912–01:27:18.429077 Asia/Shanghai. Original JSON timestamps
are UTC. It contains the compressed extension setup response and four bar
responses: market 62/index 932000 and market 47/futures IFL0, categories 8 and 9.
Each request has two records. Complete application headers, compressed bodies
and decompressed parser inputs are retained; this is not a TCP pcap.

`test_protocol_extended_fixture.py` replays these frames using partial writes
and fragmented reads. The original decoded output remains in the capture.
On replay, the word following OHLC is open interest for IFL0 and turnover for
932000. The inactive field is now null. A separate test still reproduces the
old reinterpretation of open interest as a tiny float from the original bytes.

## Quote responses captured on 2026-12-21

`quotes_20261221.json` contains 148 standard and extended server response
bodies captured after the close in Asia/Shanghai. Keys identify test cases.
Each value contains the market family, parser class, positional arguments for
`setParams`, and the complete parser input compressed with zlib and encoded
as Base64. Decode with `zlib.decompress(base64.b64decode(block))`. This storage
compression is independent of the transport. Requests, host configuration and
account information are excluded. The two wrong-market snapshots deliberately
retain the server's original 600839 placeholder.

Run `python -m pytest tests/protocol/test_quotes_replay.py` without networking.
The independent checks use the following observations.

- Separate 1-minute and 5-minute requests cover 560050 on October 20–22.
  The unadjusted, forward and backward adjusted minute responses were byte
  identical over this interval. Only one copy is stored.
- Tushare daily records for 160105.SZ on October 14 and 15 show 1 and 42 lots.
  On December 21, 501186.SH recorded 0.062 thousand yuan. Its 0x053e amount
  bytes `00 00 78 42` also give 62 yuan, matching three independent K-line requests.
  On December 21, 118078.SH and 127109.SZ show volumes of 147279 and 12212,
  and 920001.BJ shows turnover of 7336.842 thousand yuan. The latter is also
  checked against independent five-minute bars within one float32 spacing.
- The 0x051d and 0x0fb4 captures are independent requests. Index values can
  differ. The short and full 399001 requests preserve different terminal
  prices already present in the wire deltas.
- Extension ticks are checked against separately requested closes for 19
  markets. IC2701.CFX daily volume was 42126 with open interest 65530 and
  turnover 5498681.224 in ten thousand yuan. The snapshot turnover also
  agrees with the independently requested quote list. The interval responses
  contain 240 minutes each for IC2701 and 932000.

### After-close transaction replay

The 12 `current_tick_*` bodies come from standard command `0x0fc5` on
2026-12-21 at 19:14:24–19:14:30 Asia/Shanghai. Each request asked for the
latest 120 rows. The source capture is `cross-43-1797851664133428000.jsonl`,
SHA-256 `de62a05f4b27c0305c75db75443941f7cca6134138beedc7cc7fa0346c8cd0ce`.
Only the local clock check was bypassed during capture.

The same node also received dated requests for 20261221 (`0x0fb5`). Seven
`tick_*` bodies were added. Five matched existing decoded response bodies
byte for byte, including 821001 where both the 3-row and 120-row requests
returned one zero-volume record. It establishes the quoted price only.
The 12 pairs cover 1,202 records. Compare all common fields in order,
check the last price against separate daily bars, and retain the current
command's extra `num` field.

`test_handshake_policy.py` also replays the captured 501186 request and
uncompressed response including its original header. The lunchtime clock
and the wrong-command response are simulated to test client behavior.
