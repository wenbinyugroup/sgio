"""
I/O for VABS format
"""
from __future__ import annotations

import logging
from typing import Sequence, TextIO

import numpy as np

import sgio.utils as sutl
from sgio.core.property_ref_csys import (
    _csys_block_to_vabs_theta,
    property_ref_value_to_vabs_theta,
    vabs_theta_to_property_ref_csys,
)

from sgio.core.mesh import SGMesh
from sgio.iofunc._meshio import (
    is_buffer,
    _meshio_to_sg_order,
    _sg_to_meshio_order,
    _read_nodes,
    _write_nodes,
)

logger = logging.getLogger(__name__)

vabs_to_meshio_type = {
    3: 'triangle',
    6: 'triangle6',
    4: 'quad',
    8: 'quad8',
    9: 'quad9',
}

def read_buffer(f, sgdim:int, nnode:int, nelem:int, format_flag, **kwargs):
    """Read VABS mesh from buffer into an SGMesh.

    Returns
    -------
    mesh : SGMesh
        The mesh. ``cell_data['property_id']`` holds layer ids.
    layers : dict[int, tuple[int, float]]
        ``{layer_id: (material_id, theta_3)}`` built from the element lines of
        an old-format file; empty for the new format, whose layers follow the
        element block.
    """
    from sgio.core.numbering import ensure_element_ids, ensure_node_ids

    # Initialize the optional data fields
    points = []
    cells = []
    point_sets = {}
    cell_sets = {}
    field_data = {}
    cell_data = {}
    point_data = {}
    point_ids = None

    # Read nodes
    points, point_ids, line = _read_nodes(f, nnode, sgdim)
    if point_ids:
        # Map original node IDs back to array order for point_data['node_id']
        n_nodes = len(points)
        node_id = np.empty(n_nodes, dtype=int)
        for _orig_id, _idx in point_ids.items():
            node_id[_idx] = _orig_id
        point_data['node_id'] = node_id

    # Read elements
    cells, elem_ids, elem_id_to_cell_id = _read_elements(f, nelem, point_ids)
    cell_data['element_id'] = elem_ids

    # Read local coordinate system for sectional properties
    cell_prop_id, cell_csys, layers = _read_property_id_ref_csys(
        f, nelem, cells, elem_id_to_cell_id, format_flag)
    cell_data['property_id'] = cell_prop_id
    cell_data['property_ref_csys'] = cell_csys

    mesh = SGMesh(
        points,
        cells,
        point_data=point_data,
        cell_data=cell_data,
        field_data=field_data,
        point_sets=point_sets,
        cell_sets=cell_sets,
    )

    ensure_node_ids(mesh)
    ensure_element_ids(mesh)

    return mesh, layers




def _read_elements(f, nelem:int, point_ids):
    """
    """

    cells = []
    cell_type_to_index = {}
    elem_ids = []  # Element id in the original file; Same shape as cells
    elem_id_to_cell_id = {}

    counter = 0
    while counter < nelem:
        line = f.readline()
        line = line.split('!')[0].strip()
        if line == "": continue

        line = line.split()
        # if file_format.lower().startswith('v'):
        #     cell_id, node_ids = line[0], line[1:]
        # elif file_format.lower().startswith('s'):
        elem_id, node_ids = int(line[0]), line[1:]

        # Check element type
        # cell_type = ''
        # if node_ids[3] == '0':  # triangle
        #     node_ids = [int(_i) for _i in node_ids if _i != '0']
        # else:  # quadrilateral
        node_ids = [int(_i) for _i in node_ids if _i != '0']
        cell_type = vabs_to_meshio_type[len(node_ids)]

        if not cell_type in cell_type_to_index.keys():
            # cells[cell_type] = []
            cells.append([cell_type, []])
            elem_ids.append([])
            cell_type_to_index[cell_type] = len(cells) - 1
            # cell_ids[cell_type] = {}
            # prop_ids[cell_type] = []

        cell_type_id = cell_type_to_index[cell_type]
        cell_id = len(cells[cell_type_id][1])
        cells[cell_type_id][1].append([point_ids[_i] for _i in node_ids])
        elem_ids[cell_type_id].append(elem_id)
        # if file_format.lower().startswith('s'):
        # prop_ids[cell_type].append(int(prop_id))
        elem_id_to_cell_id[elem_id] = (cell_type_id, cell_id)

        counter += 1

    for _i in range(len(cells)):
        cells[_i] = tuple(cells[_i])


    return cells, elem_ids, elem_id_to_cell_id









def _read_property_id_ref_csys(file, nelem, cells, elem_id_to_cell_id, format_flag):
    """Read the data block of element property id and reference csys.

    New format (``format_flag`` 1) lines are ``elem_id layer_id theta_1``.
    Old format lines are ``elem_id mate_id theta_3 theta_1(9)``; each unique
    ``(mate_id, theta_3)`` pair becomes a layer, numbered from 1 in order of
    first appearance, so both formats yield layer ids.

    Parameters
    ----------
    file : file
        The file to read from.
    nelem : int
        The number of elements.
    cells : list
        The list of cells.
    elem_id_to_cell_id : dict
        The dictionary of element id to cell id.
    format_flag : int
        The format flag. 1 for new format, anything else for old format.

    Returns
    -------
    cell_prop_id : list
        The list of layer ids.
    cell_csys : list
        The list of reference csys.
    layers : dict[int, tuple[int, float]]
        ``{layer_id: (mate_id, theta_3)}`` for the old format; empty otherwise.
    """

    cell_prop_id = []
    cell_csys = []
    layers = {}
    layer_ids = {}  # (mate_id, theta_3) -> layer_id, old format only

    counter = 0
    while counter < nelem:
        line = file.readline()
        line = line.split('!')[0].strip()
        if line == "": continue

        line = line.split()

        elem_id = int(line[0])
        cell_block_id, cell_id = elem_id_to_cell_id[elem_id]

        if format_flag == 1:
            prop_id = int(line[1])
            theta_1 = sutl.fortran_float(line[2])
        else:
            key = (int(line[1]), sutl.fortran_float(line[2]))
            if key not in layer_ids:
                layer_ids[key] = len(layer_ids) + 1
                layers[layer_ids[key]] = key
            prop_id = layer_ids[key]
            nnode = len(cells[cell_block_id][1][cell_id])
            theta_1 = _old_format_theta_1(
                [sutl.fortran_float(v) for v in line[3:12]], nnode, elem_id)

        if cell_block_id > len(cell_csys) - 1:
            _ncell = len(cells[cell_block_id][1])
            cell_prop_id.append(np.zeros(_ncell, dtype=int))
            cell_csys.append(np.zeros((_ncell, 9), dtype=float))

        cell_prop_id[cell_block_id][cell_id] = prop_id
        cell_csys[cell_block_id][cell_id] = vabs_theta_to_property_ref_csys(theta_1)

        counter += 1

    return cell_prop_id, cell_csys, layers


def _old_format_theta_1(values: list[float], nnode: int, elem_id: int) -> float:
    """Reduce old-format nodal ``theta_1(9)`` to one element value.

    Parameters
    ----------
    values : list of float
        The nine ``theta_1`` values of the element line.
    nnode : int
        Number of nodes of the element.
    elem_id : int
        Element id, used in the error message.

    Returns
    -------
    float
        ``theta_1(1)`` when ``theta_1(2)`` is the uniform marker 540, or when
        all nodal values are equal.

    Raises
    ------
    ValueError
        If the nodal values differ; sgio stores one ``theta_1`` per element.
    """
    if values[1] == 540.0:
        return values[0]
    nodal = values[:nnode]
    if any(v != nodal[0] for v in nodal):
        raise ValueError(
            f'Element {elem_id}: nodal theta_1 values {nodal} differ; '
            'only a uniform theta_1 per element is supported.'
        )
    return nodal[0]









# ====================================================================

def write(
    filename, mesh, sgdim, model_space='', prop_ref_y='x',
    int_fmt='8d', float_fmt="20.9e"):
    """Write mesh to VABS format file."""
    if is_buffer(filename, 'w'):
        write_buffer(
            filename, mesh, sgdim, model_space=model_space, prop_ref_y=prop_ref_y,
            int_fmt=int_fmt, float_fmt=float_fmt)
    else:
        with open(filename, 'at') as file:
            write_buffer(
                file, mesh, sgdim, model_space=model_space, prop_ref_y=prop_ref_y,
                int_fmt=int_fmt, float_fmt=float_fmt)



def write_buffer(
    file, mesh, sgdim, model_space='', prop_ref_y='x',
    int_fmt='8d', float_fmt="20.9e"
    ):
    """Write mesh data to VABS format buffer.

    Automatically ensures node and element IDs comply with VABS format requirements
    (consecutive numbering starting from 1). If renumbering is needed, emits a
    UserWarning with details of the changes.

    Parameters
    ----------
    file : file
        The file buffer to write to.
    mesh : SGMesh
        The mesh object containing points, cells, and associated data.
        Node/element IDs in mesh.point_data['node_id'] and mesh.cell_data['element_id']
        will be automatically renumbered if they do not meet VABS requirements.
    sgdim : int
        The spatial dimension of the structural gene (2 or 3).
    model_space : str, optional
        The model coordinate space ('xy', 'yz', 'zx'), by default ''.
    prop_ref_y : str, optional
        Reference axis for property coordinate system ('x', 'y', 'z'), by default 'x'.
    int_fmt : str, optional
        Format string for integer output, by default '8d'.
    float_fmt : str, optional
        Format string for float output, by default "20.9e".

    Returns
    -------
    None
        Writes mesh data directly to the file buffer.

    Notes
    -----
    - Node and element IDs are automatically generated if missing
    - Non-consecutive IDs are automatically renumbered (with warning)
    - VABS requires consecutive 1-based numbering: [1, 2, 3, ...]

    Warns
    -----
    UserWarning
        If node or element IDs are renumbered to meet format requirements.

    Examples
    --------
    >>> from io import StringIO
    >>> f = StringIO()
    >>> write_buffer(f, mesh, sgdim=2, model_space='xy')
    # If mesh has non-consecutive IDs, you'll see:
    # UserWarning: Node IDs were automatically renumbered...
    """
    from sgio.core.numbering import (
        auto_renumber_for_format,
        ensure_element_ids,
        ensure_node_ids,
    )

    ensure_node_ids(mesh)
    ensure_element_ids(mesh)
    auto_renumber_for_format(mesh, format="vabs", logger=logger)

    _node_id = mesh.point_data.get("node_id", [])

    _write_nodes(
        file, mesh.points, sgdim, node_id=_node_id,
        model_space=model_space,
        int_fmt=int_fmt, float_fmt=float_fmt
    )

    # IDs are always ensured above; keep a defensive fallback.
    if 'element_id' not in mesh.cell_data:
        mesh.cell_data['element_id'] = []
    _write_elements(
        file, mesh.cells, mesh.cell_data['element_id'], _node_id,
        int_fmt=int_fmt
        )

    try:
        if prop_ref_y == 'x':
            property_ref_csys = mesh.cell_data['property_ref_x']
        elif prop_ref_y == 'y':
            property_ref_csys = mesh.cell_data['property_ref_y']
        elif prop_ref_y == 'z':
            property_ref_csys = mesh.cell_data['property_ref_z']
    except KeyError:
        try:
            property_ref_csys = mesh.cell_data['property_ref_csys']
        except KeyError:
            property_ref_csys = None

    _write_property_id_ref_csys(
        file,
        mesh.cell_data['property_id'],
        property_ref_csys,
        mesh.cell_data['element_id'],
        model_space=model_space,
        ref_y=prop_ref_y,
        int_fmt=int_fmt,
        float_fmt=float_fmt
    )




def _write_elements(
    f, cells, elem_id, node_id,
    int_fmt:str='8d'
    ):
    """Write element connectivity data to VABS format file.

    Parameters
    ----------
    f : file
        The file object to write to.
    cells : list
        List of cell blocks containing element connectivity data.
    elem_id : list
        List of element IDs for each cell block. If empty, IDs are auto-generated.
    node_id : list
        List of node IDs for renumbering (currently unused).
    int_fmt : str, optional
        Format string for integer output, by default '8d'.

    Returns
    -------
    None
        Modifies elem_id list in-place if auto-generating element IDs.
    """
    if len(elem_id) == 0:
        generate_eid = True
    else:
        generate_eid = False
    # elem_ids = []

    # if len(node_id) > 0:
    #     _node_id = node_id.tolist()

    sfi = '{:' + int_fmt + '}'

    consecutive_index = 0
    for k, cell_block in enumerate(cells):
        cell_type = cell_block.type
        node_idcs = _meshio_to_sg_order(
            cell_type, cell_block.data,
            node_id=node_id)

        # print(f'cell_block.data = {cell_block.data}')
        # print(f'node_idcs = {node_idcs}')

        # _cid_to_eid = []
        if generate_eid:
            elem_id.append([])

        for i, c in enumerate(node_idcs):

            if generate_eid:
                _eid = consecutive_index + i + 1
                elem_id[k].append(_eid)
            else:
                _eid = int(elem_id[k][i])

            _nums = [_eid, ]  # Element id

            # if renumber_nodes:
            #     # Get the index of node id in node_id
            #     # print(f'c = {c.tolist()}')
            #     logger.debug(f'c = {c.tolist()}')
            #     _nids = [_node_id.index(_i) + 1 for _i in c.tolist() if _i != 0]
            #     # print(f'_nids = {_nids}')
            #     logger.debug(f'_nids = {_nids}')
            #     _nums.extend(_nids)
            # else:
            # Ensure node ids are integers
            _nums.extend([int(x) for x in c.tolist()])  # Node ids

            # Write the numbers
            fmt = ''.join([sfi,]*len(_nums))
            f.write(fmt.format(*_nums))
            # logger.debug('sfi = {}'.format(sfi))
            # sui.writeFormatIntegers(f, _nums, fmt=sfi, newline=False)
            if k == 0 and i == 0:  f.write('  ! element connectivity')
            f.write('\n')

            # _cid_to_eid.append(_eid)

        # elem_ids.append(_cid_to_eid)

        consecutive_index += len(node_idcs)

    f.write('\n')
    return




def _write_property_id_ref_csys(
    file: TextIO,
    cell_prop_id: Sequence[Sequence[int]],
    cell_csys: Sequence[Sequence[object]] | None,
    elem_ids: Sequence[Sequence[int]],
    model_space: str = '',
    ref_y: str = 'x',
    int_fmt: str = '8d',
    float_fmt: str = '20.12e',
) -> None:
    """Write the property id and reference csys (theta_1) to the file.

    Parameters
    ----------
    file : file
        The file to write to.
    cell_prop_id : list of lists
        The property id for each cell.
    cell_csys : list of lists
        The reference csys for each cell.
    elem_ids : list of lists
        The element id for each cell.
    ref_y : str
        The reference y-axis for the reference csys.
    int_fmt : str
        The format string for the integer.
    float_fmt : str
        The format string for the float.

    Returns
    -------
    None
    """

    # sfi = '{:' + int_fmt + '}'
    # sff = ''.join(['{:' + float_fmt + '}', ]*9)
    sfmt = ''.join([
        '{:' + int_fmt + '}',
        '{:' + int_fmt + '}',
        '{:' + float_fmt + '}'
    ])

    for i, block_data in enumerate(cell_prop_id):
        if len(block_data) == 0:
            continue
        try:
            csys_block = None if cell_csys is None else cell_csys[i]
        except (IndexError, TypeError, ValueError):
            csys_block = None

        angles = None
        if (
            isinstance(csys_block, np.ndarray)
            and csys_block.shape == (len(block_data), 9)
            and csys_block.dtype.kind in "biuf"
        ):
            angles = _csys_block_to_vabs_theta(csys_block, model_space)

        for j, prop_id in enumerate(block_data):
            elem_id = int(elem_ids[i][j])
            theta_1 = 0.0
            if angles is not None:
                theta_1 = float(angles[j])
            elif csys_block is not None:
                try:
                    theta_1 = property_ref_value_to_vabs_theta(csys_block[j], model_space)
                except (IndexError, TypeError, ValueError):
                    pass

            file.write(sfmt.format(elem_id, int(prop_id), theta_1))
            file.write('\n')

    file.write('\n')
    return
