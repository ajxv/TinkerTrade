# Angel One Broker Adapter

Features:
- Simulation-first; live only when --live used.
- Automatic instrument metadata loading (CSV or JSON fallback).
- Symbol alias mapping (-EQ root, NAME field).
- Market order simulation; live market order scaffold.
- Product type support: CNC (delivery), MIS (intraday).
- Authentication precedence: TOTP+MPIN > TOTP+password > PIN.
- TOTP (pyotp) optional; MPIN fallback; password deprecated (AB7001).

## Environment Variables
| Variable | Purpose |
|----------|---------|
| ANGELONE_API_KEY | API key |
| ANGELONE_CLIENT_ID | Client code |
| ANGELONE_CLIENT_SECRET | Legacy password (may be deprecated) |
| ANGELONE_PIN | Static PIN fallback |
| ANGELONE_MPIN | MPIN for new auth flow |
| ANGELONE_TOTP_SECRET | Base32 secret for TOTP (pyotp) |
| ANGELONE_INSTRUMENTS_FILE | Local CSV (optional) |
| ANGELONE_INSTRUMENTS_URL | Override JSON URL |

## Authentication Logic
1. If simulation: skip network call.
2. Generate TOTP if secret present (requires pyotp).
3. Try password path if client_secret present.
   - On AB7001 or failure with MPIN available -> switch to MPIN.
4. MPIN path using available SDK method.
5. PIN fallback if nothing else.

## Going Live (Intraday MIS Example)
```bash
export BROKER=angelone STRATEGY=macd SIMULATION=false ORDER_PRODUCT=MIS ORDER_QUANTITY=1 \
ANGELONE_API_KEY=... ANGELONE_CLIENT_ID=... ANGELONE_MPIN=123456 ANGELONE_TOTP_SECRET=BASE32...
python main.py --broker angelone --strategy macd --interval 5m --limit 160 --product MIS --quantity 1 --live
```

## Safety Checklist
- Start with single symbol (custom symbols.txt).
- Verify trades.csv shows product and simulate flag.
- Keep quantity=1 until stable.

## Troubleshooting
| Symptom | Hint |
|---------|------|
| AB7001 | Provide ANGELONE_MPIN and optionally TOTP secret; password disabled |
| OTP errors | Sync system clock (NTP) |
| Empty candles (live) | Market closed or unsupported interval |
| No trades | Strategy in hold state; adjust params |

