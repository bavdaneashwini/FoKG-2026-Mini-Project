"""Retain the historical exact-lookup entry point using the shared batch checker."""

from factCheck import ROOT, main


if __name__ == "__main__":
    main(default_output=ROOT / "experiments/v3_direct", default_strategy="exact")
