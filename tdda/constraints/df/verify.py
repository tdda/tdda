# -*- coding: utf-8 -*-

"""
Support for Pandas constraint verification from the command-line tool

Verify constraints using CSV files, or Pandas or R DataFrames saved as
parquet files, against a constraints from .tdda JSON constraints file.
"""

USAGE = """

Parameters:

  * input is one of:

      - a csv file. Can be - to read from standard input.
      - a parquet file
      - any of the other supported data sources

  * constraints.tdda, if provided, is a JSON .tdda file constaining
    constraints.

If no constraints file is provided, a file with the same path as the
input file, with a .tdda extension will be tried.

"""

import os
import sys

from io import StringIO

import pandas as pd
import numpy as np

from tdda import __version__
from tdda.constraints.flags import verify_parser, verify_flags, check_constraints_file
from tdda.constraints.df.constraints import verify_df, load_df

from tdda.state import get_config
from tdda.utils import handle_tilde, nvl, cprint, tdda_path_info


def verify_df_from_file(
    df_path,
    constraints_path,
    verbose=True,
    md_path=None,
    engine=None,
    backend=None,
    **kwargs,
):
    """
    Verify that the data in the file provided satisfies the constraints
    in the JSON ``.tdda`` file provided.

    Args:
        df_path: Path to a file to be verified (CSV or parquet).
            Use ``None`` or ``'-'`` to read from stdin.
        constraints_path: Path to a JSON ``.tdda`` file, an in-memory
            ``DatasetConstraints`` object, or a dictionary with the
            structure of a ``.tdda`` file. If ``None``, uses
            ``df_path`` with its extension replaced by ``.tdda``.
        verbose: If ``True`` (the default), print the verification.
        md_path: Metadata path for serial data, if any.
        engine: ``'pandas'`` or ``'polars'``. Defaults to config,
            then ``'pandas'``.
        backend: Pandas dtype backend (``'numpy_nullable'``,
            ``'pyarrow'``, etc.).
        **kwargs: Passed to ``verify_df``.

    Returns:
        ``tdda.constraints.df.constraints.DFVerification`` object.
    """
    if df_path == '-' or df_path is None:
        df_path = StringIO(sys.stdin.read())
        if constraints_path is None:
            print('No constraints file specified.', file=sys.stderr)
            sys.exit(1)
    if constraints_path is None:
        stem, ext = os.path.splitext(df_path)
        constraints_path = stem + '.tdda'
    check_constraints_file(constraints_path)

    df = load_df(df_path, md_path=md_path, engine=engine, backend=backend)
    v = verify_df(
        df, constraints_path, md_path=md_path, backend=backend, **kwargs
    )
    if verbose:
        cprint(v)
    return v


def df_verify_parser():
    parser = verify_parser(USAGE)
    parser.add_argument('input', nargs=1, help='CSV or parquet file')
    parser.add_argument(
        'constraints', nargs='?', help='constraints file to verify against'
    )
    return parser


def df_verify_params(args):
    parser = df_verify_parser()
    params = {}
    flags = verify_flags(parser, args, params)
    params['df_path'] = flags.input[0] if flags.input else None
    params['constraints_path'] = flags.constraints
    return params


class DFVerifier:
    def __init__(self, argv, verbose=False):
        self.argv = argv
        self.verbose = verbose

    def verify(self):
        params = df_verify_params(self.argv[1:])
        inpath = params['df_path']
        path = tdda_path_info(inpath).path
        if path is not None and path != '-' and not os.path.isfile(path):
            print('%s does not exist' % path)
            sys.exit(1)
        return verify_df_from_file(verbose=self.verbose, **params)


def main(argv, verbose=True):
    if len(argv) > 1 and argv[1] in ('-v', '--version'):
        print(__version__)
        sys.exit(0)
    v = DFVerifier(argv)
    v.verify()


if __name__ == '__main__':
    main(sys.argv)
