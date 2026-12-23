"""Pydantic models of the contract.

One module for each file of `contracts/schemas/`, and `api` for the schemas of
`contracts/openapi.yaml`. S0 owns this package. Every session imports from it
and changes none of it: a change of a model is a change of the contract.
"""
