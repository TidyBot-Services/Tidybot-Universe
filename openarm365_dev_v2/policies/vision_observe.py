from robot_sdk import sensors, yolo
print(sensors.get_observation())
result = yolo.segment_camera_3d('apple, mug, bottle, bowl, sink, cabinet, drawer, microwave, stove', camera_id='overview')
print(result.class_names)
for detection in result.detections:
    print(detection.class_name, detection.bbox, detection.position_3d,
          yolo.to_world(detection, camera_id='overview'))
