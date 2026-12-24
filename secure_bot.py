"""Compatibility entry point; use the same monthly-code bot as main.py."""
import asyncio
import main

if __name__ == "__main__":
    asyncio.run(main.main())
