"""Attention contract: what may reach a person, where, how it looks and how it is answered."""
from .contract import load, validate
from .feed import assess, check
from .render import plain_text, render

__all__ = ['assess', 'check', 'load', 'plain_text', 'render', 'validate']
