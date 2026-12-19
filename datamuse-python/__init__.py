"""
datamuse_python
~~~~~~~~~~~~~~~

A clean Python wrapper for the Datamuse word-finding API.

    >>> from datamuse_python import Datamuse
    >>> dm = Datamuse()
    >>> dm.rhymes("cat")
    ['bat', 'hat', 'mat', 'sat', 'fat', 'rat', 'vat', 'flat', 'brat', 'chat']
"""

from .DatamusePython import Datamuse

__all__ = ["Datamuse"]
__version__ = "2.0.0"
__author__ = "Animesh Srivastava"