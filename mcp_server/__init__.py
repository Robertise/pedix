"""Pedix as an MCP server: read-only, deterministic PedOnto tools. No language model, no network, no database."""

from .tools import (
    DISCLAIMER,
    PedOntoTools,
)

__all__ = ["DISCLAIMER", "PedOntoTools"]
