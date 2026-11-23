from robot_sdk import sensors, arm
observation = sensors.get_observation()
print(observation)
arm.move_delta(dx=0, dy=0, dz=0.01)
