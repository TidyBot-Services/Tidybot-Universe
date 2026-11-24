"""Tasks that keep "Goal picture not available", each with the plain reason."""
from .core import unavailable

unavailable('close_blender_lid',
            'In the rebuilt scene the official check expects the lid 15-30 cm away from the jar, so no lid pose '
            'both rests on the jar and passes.')
unavailable('recycle_bottles_by_type',
            'The official check reads a value that only exists when the scene is first generated, so it cannot '
            'run on the rebuilt scene.')
unavailable('scrub_cutting_board',
            'The official check only counts scrubbing while the robot holds the sponge over several steps; a '
            'teleport cannot honestly show that.')
unavailable('stir_vegetables',
            'The official check only counts stirring while the robot holds the spatula over several steps; a '
            'teleport cannot honestly show that.')
