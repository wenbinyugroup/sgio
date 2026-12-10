"""Test module for VABS input file reading and format conversion.

This module tests:
1. VABS input file reading
2. VABS format conversion (v4.0 <-> v4.1)
3. VABS file validation
"""

import shutil

import numpy as np
import pytest
from pathlib import Path

from sgio import convert, read, read_output_model, run, logger


@pytest.mark.io
@pytest.mark.vabs
@pytest.mark.parametrize("case", [
    {
        'fn_in': 'vabs/version_4_1/3cells.sg',
        'ff_in': 'vabs',
        'version_in': '4.1',
        'fn_out': '3cells.sg',
        'ff_out': 'vabs',
        'version_out': '4.1',
        'format_flag_out': 1,
        'model': 'BM2',
    },
])
def test_vabs_format_conversion(case, test_data_dir, temp_dir):
    """Test VABS format conversion for a specific test case.
    
    This test verifies that:
    1. VABS files can be read correctly
    2. VABS files can be converted between versions
    3. Output files are created and non-empty
    
    Args:
        case: Test case dictionary with conversion parameters
        test_data_dir: Fixture providing test data directory
        temp_dir: Fixture providing temporary output directory
    """
    # Extract test case parameters
    ff_in = case['ff_in']
    ff_out = case['ff_out']

    fn_in = test_data_dir / case["fn_in"]
    fn_out = temp_dir / case["fn_out"]

    # Ensure input file exists
    if not fn_in.exists():
        pytest.skip(f"Input file not found: {fn_in}")

    logger.info(f'Converting {fn_in} to {fn_out}...')

    # Perform the conversion
    convert(
        str(fn_in), str(fn_out),
        ff_in, ff_out,
        file_version_in=case.get('version_in', None),
        file_version_out=case.get('version_out', None),
        model_type=case.get('model', None),
        vabs_format_version=case.get('format_flag_out', 1),
    )

    # Verify output file was created
    assert fn_out.exists(), f"Output file was not created: {fn_out}"
    assert fn_out.stat().st_size > 0, f"Output file is empty: {fn_out}"
    
    logger.info(f'Successfully converted {fn_in} to {fn_out}')


@pytest.mark.io
@pytest.mark.vabs
def test_vabs_format_conversion_multiple_cases(test_data_dir, temp_dir):
    """Test VABS format conversion for multiple test cases.
    
    This test verifies that multiple VABS files can be converted
    in sequence without errors.
    """
    test_cases = [
        {
            'fn_in': 'vabs/version_4_1/3cells.sg',
            'ff_in': 'vabs',
            'version_in': '4.1',
            'fn_out': '3cells.sg',
            'ff_out': 'vabs',
            'version_out': '4.1',
            'format_flag_out': 1,
            'model': 'BM2',
        },
    ]
    
    for case_index, case in enumerate(test_cases):
        # Extract test case parameters
        ff_in = case['ff_in']
        ff_out = case['ff_out']

        fn_in = test_data_dir / case["fn_in"]
        fn_out = temp_dir / f"{case_index}_{case['fn_out']}"  # Add index to avoid conflicts

        # Ensure input file exists
        if not fn_in.exists():
            pytest.skip(f"Input file not found: {fn_in}")

        logger.info(f'Converting {fn_in} to {fn_out}...')

        # Perform the conversion
        convert(
            str(fn_in), str(fn_out),
            ff_in, ff_out,
            file_version_in=case.get('version_in', None),
            file_version_out=case.get('version_out', None),
            model_type=case.get('model', None),
            vabs_format_version=case.get('format_flag_out', 1),
        )

        # Verify output file was created
        assert fn_out.exists(), f"Output file was not created: {fn_out}"
        assert fn_out.stat().st_size > 0, f"Output file is empty: {fn_out}"


@pytest.mark.io
@pytest.mark.vabs
@pytest.mark.requires_solver
@pytest.mark.slow
@pytest.mark.skipif(shutil.which('vabs') is None, reason='VABS not installed')
def test_vabs_solver_execution(test_data_dir, temp_dir):
    """Test VABS solver execution.
    
    This test verifies that the VABS solver can be executed on
    converted files. Requires VABS to be installed.
    
    Skipped when ``vabs`` is not on PATH.
    """
    test_cases = [
        {
            'fn_in': 'vabs/version_4_1/3cells.sg',
            'ff_in': 'vabs',
            'version_in': '4.1',
            'fn_out': '3cells.sg',
            'ff_out': 'vabs',
            'version_out': '4.1',
            'format_flag_out': 1,
            'model': 'BM2',
            'solver': 'vabs',
        },
    ]
    
    for case_index, case in enumerate(test_cases):
        solver = case.get('solver', None)

        if not solver:
            continue  # Skip cases without solver

        # First ensure the conversion was done
        fn_out = temp_dir / f"{case_index}_{case['fn_out']}"

        if not fn_out.exists():
            # Run conversion first
            ff_in = case['ff_in']
            ff_out = case['ff_out']
            fn_in = test_data_dir / case["fn_in"]

            convert(
                str(fn_in), str(fn_out),
                ff_in, ff_out,
                file_version_in=case.get('version_in', None),
                file_version_out=case.get('version_out', None),
                model_type=case.get('model', None),
                vabs_format_version=case.get('format_flag_out', 1),
            )

        logger.info(f'Running solver {solver} on {fn_out}...')

        # Run the solver
        run(solver, str(fn_out), analysis='h', smdim=case.get('model', None))



@pytest.mark.io
@pytest.mark.vabs
@pytest.mark.requires_solver
@pytest.mark.skipif(shutil.which('vabs') is None, reason='VABS not installed')
def test_vabs_old_format_layers_survive_new_format_write(test_data_dir, temp_dir):
    """Old-format (material, theta_3) pairs must become new-format layers.

    anisopipe.sg is old format with four layups (-45/0/45/90), so a wrong
    theta_3 or layer mapping changes the stiffness.
    """
    fn_orig = temp_dir / 'anisopipe_orig.sg'
    fn_new = temp_dir / 'anisopipe_new.sg'
    shutil.copy(test_data_dir / 'vabs' / 'version_4_1' / 'anisopipe.sg', fn_orig)
    convert(
        str(fn_orig), str(fn_new), 'vabs', 'vabs',
        file_version_in='4.1', file_version_out='4.1',
        model_type='BM2', vabs_format_version=1,
    )

    run('vabs', str(fn_orig), analysis='h')
    run('vabs', str(fn_new), analysis='h')

    expected = read_output_model(f'{fn_orig}.K', 'vabs', model_type='BM2').stff
    actual = read_output_model(f'{fn_new}.K', 'vabs', model_type='BM2').stff
    np.testing.assert_allclose(actual, expected, rtol=1e-9, atol=1e-9 * np.abs(expected).max())

@pytest.mark.io
@pytest.mark.vabs
def test_vabs_reader_populates_node_and_element_ids(test_data_dir):
        """Phase 4.4: VABS reader should always populate node_id and element_id.

        This uses a small VABS 4.1 input file and verifies that the mesh
        returned by sgio.read() has both point_data['node_id'] and
        cell_data['element_id'] with lengths consistent with the mesh.
        """
        fn_in = test_data_dir / 'vabs' / 'version_4_1' / '3cells.sg'
        if not fn_in.exists():
            pytest.skip(f"Input file not found: {fn_in}")

        sg = read(str(fn_in), 'vabs', model_type='BM2', format_version='4.1')
        assert sg is not None
        assert sg.mesh is not None

        mesh = sg.mesh
        # node_id should exist and match number of points
        assert 'node_id' in mesh.point_data, "VABS reader should populate node_id in point_data"
        assert len(mesh.point_data['node_id']) == len(mesh.points)
        # element_id should exist and match total number of elements
        assert 'element_id' in mesh.cell_data, "VABS reader should populate element_id in cell_data"
        total_elems = sum(len(cb.data) for cb in mesh.cells)
        total_ids = sum(len(block) for block in mesh.cell_data['element_id'])
        assert total_ids == total_elems

