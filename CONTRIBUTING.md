# Contributing to Quotex Predictor

Thank you for your interest in contributing! This project is a technical analysis system for educational/paper trading purposes.

## Getting Started

1. Fork the repository
2. Clone your fork: `git clone https://github.com/your-username/quotex-predictor`
3. Create a feature branch: `git checkout -b feature/amazing-feature`
4. Make your changes
5. Run tests: `./run_tests.sh` (when available)
6. Commit: `git commit -m "Add amazing feature"`
7. Push: `git push origin feature/amazing-feature`
7. Open a Pull Request

## Code Style

- **Python**: Follow PEP 8 (use `black` formatter)
- **Shell**: Use `shellcheck` for scripts
- **Documentation**: Update relevant `.md` files
- **Commits**: Use conventional commits (`feat:`, `fix:`, `docs:`, `refactor:`)

## Adding Features

### New Technical Indicator
1. Add to `quotex.py` (shared engine)
2. Update `predictor.py` integration
3. Add to backtest enrichment in `backtest_predictor.py`
4. Document in `docs/ARCHITECTURE.md`

### New Fallback Asset
1. Add to fallback list in launcher
2. Verify asset exists in Quotex instruments
3. Test health check logic
4. Update `docs/FALLBACK_SYSTEM.md`

### New Backtest Metric
1. Add to `BacktestStats` dataclass
2. Calculate in `calculate_stats()`
3. Output to CSV in `write_*_csv()`
2. Update `docs/IMPROVEMENT_GUIDE.md`

## Testing

```bash
# Run predictor test
cd skill/scripts
source venv/bin/activate
python3 -m pytest tests/ -v  # when tests exist

# Test backtest
./run_backtest.sh --asset EURUSD_otc --quick

# Test predictor
timeout 30 ./run_predictor.sh --asset EURUSD_otc
```

## Reporting Issues

Use GitHub Issues with:
- Clear title
- Steps to reproduce
- Expected vs actual behavior
- Logs (redact credentials!)
- Environment (OS, Python version, pyquotex version)

## Security

- **Never commit credentials** (`.env`, API keys, tokens)
- Use `.env.example` for templates
- Report security issues privately

## License

By contributing, you agree your contributions will be licensed under the MIT License.