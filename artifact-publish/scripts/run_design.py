import runpy
import sys
from pathlib import Path


def run(source, target):
    if source.name == 'HullParameterization.py':
        import numpy as np

        params = np.loadtxt(source.with_name('design.csv'), delimiter=',').reshape(45)
        hull = runpy.run_path(str(source))['Hull_Parameterization'](params)
        hull.gen_stl(
            NUM_WL=100,
            PointsPerWL=800,
            bit_AddTransom=1,
            bit_AddDeckLid=1,
            namepath=str(target.with_suffix('')),
        )
        return
    import cadquery as cq

    objects = []

    def show_object(obj, *args, **kwargs):
        objects.append(obj)

    namespace = runpy.run_path(str(source), init_globals={'show_object': show_object})
    result = objects[-1] if objects else namespace['result']
    cq.exporters.export(result, str(target))


if __name__ == '__main__':
    run(Path(sys.argv[1]), Path(sys.argv[2]))
