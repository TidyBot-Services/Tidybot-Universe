"""Current RGB through the same read-only sim.render path as oracle perception."""
import base64
import io
import re
from PIL import Image


def camera_images(env, *, franka=False):
    from openarm365_dev_v2.oracle_perception import CAMERAS
    cameras=({name:name for name in ('robot0_agentview_left','robot0_agentview_right',
        'robot0_agentview_center','robot0_eye_in_hand')} if franka else CAMERAS)
    images={};errors=[]
    for camera,native in cameras.items():
        try:
            rgb=env.sim.render(640,480,camera_name=native,depth=False)
            output=io.BytesIO()
            Image.fromarray(rgb[::-1]).convert('RGB').save(output,format='JPEG',quality=92)
            images[camera]=base64.b64encode(output.getvalue()).decode('ascii')
        except Exception as exc:
            errors.append(dict(camera=camera,error_class=type(exc).__name__,message=str(exc)))
    return dict(camera_images=images,image_errors=errors)


def publish_probe_images(workspace, probe_id, raw):
    """Keep encoded RPC images out of public JSON. Surface every failed export."""
    from .dev_agent_diagnostics import screen_text
    from .dev_agent_image_usage import record_usage
    images=[];errors=list(raw.get('image_errors',[]))
    for camera,data in raw.get('camera_images',{}).items():
        try:
            if not re.fullmatch(r'[A-Za-z0-9_-]+',camera):raise ValueError('invalid_camera_name')
            name=f'probes/{probe_id}/images/{camera}.jpg'
            workspace.publish(name,base64.b64decode(data,validate=True));images.append(name)
        except Exception as exc:
            errors.append(dict(camera=camera,error_class=type(exc).__name__,message=str(exc)))
    record_usage(workspace.private,'observe:'+probe_id,dict(dev_observe_images_saved=len(images)))
    return dict(images=images,image_errors=[{k:screen_text(str(v)) for k,v in row.items()} for row in errors])
