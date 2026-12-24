"""The fetch tool of decision D-18: from one SharePoint folder to `raw` of the file store.

`graph.py` holds every call to Microsoft Graph, `fetch.py` is the tool, and `scheduled.py` is
what a daily timer starts. The package is no adapter of an interface, and no module outside it
imports it. Rules: docs/specs/12-sharepoint-intake.md.
"""
