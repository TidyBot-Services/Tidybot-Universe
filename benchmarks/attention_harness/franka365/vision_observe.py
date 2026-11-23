from robot_sdk import sensors, yolo, arm
observation = sensors.get_observation()
print(observation)
print(yolo.segment_camera_3d('drawer handle, cabinet handle, apple', 'overview').class_names)
arm.move_delta(dx=0, dy=0, dz=0.01)
