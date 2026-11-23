"""Closed inventory for an additional robot config in a dev-local snapshot."""
from pathlib import Path
import xml.etree.ElementTree as ET

ASSETS = Path('curobo_v2/service/curobo_service/assets')
FRANKA_CONFIG = str(ASSETS / 'franka_omron.yml')


def robot_manifest(repo, config):
    # Additional embodiments are explicit; no arbitrary files or external URDFs.
    if config != FRANKA_CONFIG:
        raise ValueError('Unsupported additional dev robot configuration')
    import yaml  # lazy: the create subprocess may run without PyYAML
    from .dev_local import checked_source, sha
    document = yaml.safe_load(checked_source(repo, config).read_text())
    kin = document['robot_cfg']['kinematics']
    urdf = ASSETS / kin['urdf_path']
    asset_root = ASSETS / kin['asset_root_path']
    names = {config, str(urdf), str(ASSETS / kin['collision_spheres'])}
    xml = ET.parse(checked_source(repo, str(urdf))).getroot()
    for mesh in xml.findall('.//mesh'):
        names.add(str(asset_root / mesh.attrib['filename']))
    return {name: sha(checked_source(repo, name)) for name in sorted(names)}
