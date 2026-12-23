"""The HTTP routes: one module per group of operations of `contracts/openapi.yaml`.

`errors.py` and `health.py` are S0's. Every other module is a stub with the
final paths, parameters, response models and response codes; its owning
session fills in the bodies and changes no decorator.
"""
