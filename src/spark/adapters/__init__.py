"""Concrete adapters that bind capabilities to their consumers.

Browser and storage adapters live in their own subpackages.  There is no
generic port registry here: a new adapter should arrive together with the
caller that needs it, not as a protocol reserved for a hypothetical future.
"""

from __future__ import annotations
