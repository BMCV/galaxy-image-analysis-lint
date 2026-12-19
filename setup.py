#!/usr/bin/env python

from setuptools import setup

version = dict()
with open('gialint/version.py') as f:
    exec(f.read(), version)


setup(
    name='gialint',
    version=version['__version__'],
    description='Linter for tool wrappers in Galaxy Image Analysis',
    author='Leonid Kostrykin',
    author_email='leonid.kostrykin@bioquant.uni-heidelberg.de',
    url='https://kostrykin.com',
    license='MIT',
    packages=['gialint', 'gialint._checks', 'gialint.utils'],
    python_requires='>=3.11',
    install_requires=[
        'galaxy-util>=25.0',
        'galaxy-tool-util>=25.0',
        'lxml>=6.0.2',
        'Cheetah3>=3.2.6.post1',
        'legacy-cgi>=2.6.4; python_version >= "3.13"',  # required by Cheetah3 for Python 3.13+
        'pyyaml>=6.0.3',
        'numpy>=1.23.5',
        'giatools[omezarr]>=0.7.4',
        'imagecodecs>=2025.11.11',
    ],
)
