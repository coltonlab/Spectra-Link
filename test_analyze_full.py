import traceback
from pymatgen.core import Lattice, Structure
from pymatgen.analysis.local_env import CrystalNN
from pymatgen.analysis.graphs import StructureGraph
import networkx as nx
import numpy as np

metals = {'Pb', 'Sn', 'Ge', 'Cu', 'Bi', 'Sb'}
halogens = {'I', 'Br', 'Cl', 'F'}

s = Structure(Lattice.cubic(4.2), ['Cs', 'Pb', 'I', 'I', 'I'], [[0,0,0], [0.5,0.5,0.5], [0.5,0.5,0], [0.5,0,0.5], [0,0.5,0.5]])

try:
    nn = CrystalNN(distance_cutoffs=None, x_diff_weight=0.0, porous_adjustment=False)
    sg = StructureGraph.from_local_env_strategy(s, nn)

    nx_graph = sg.graph.to_undirected()
    components = list(nx.connected_components(nx_graph))
    inorganic_sites = []

    for comp in components:
        has_metal = any(s[n].species_string in metals for n in comp)
        if has_metal:
            inorganic_sites.extend(list(comp))

    z_fracs = np.array([s[i].frac_coords[2] for i in inorganic_sites])
    z_span = z_fracs.max() - z_fracs.min()
    if z_span > 0.5:
        z_fracs = (z_fracs + 0.5) % 1.0

    c_length = s.lattice.c
    well_thickness = (z_fracs.max() - z_fracs.min()) * c_length
    barrier_thickness = c_length - well_thickness

    mxm_angles = []
    
    for n in inorganic_sites:
        site = s[n]
        if site.species_string in halogens:
            # Find all connected Metals to this Halogen
            connected = sg.get_connected_sites(n)
            metals_attached = [cs for cs in connected if cs.site.species_string in metals]
            
            # An bridging halogen should connect exactly 2 metals
            if len(metals_attached) == 2:
                m1 = metals_attached[0].site
                m2 = metals_attached[1].site
                
                # Calculate vector from Halogen to Metal 1 & 2
                v1 = m1.coords - site.coords
                v2 = m2.coords - site.coords
                
                # Cosine rule for angle
                cosine_angle = np.dot(v1, v2) / (np.linalg.norm(v1) * np.linalg.norm(v2))
                angle = np.degrees(np.arccos(np.clip(cosine_angle, -1.0, 1.0)))
                mxm_angles.append(angle)

    if mxm_angles:
        avg_angle = np.mean(mxm_angles)
        min_angle = np.min(mxm_angles)
        print(f"avg_angle: {avg_angle}, min_angle: {min_angle}")
    else:
        print("No bridging halogens found.")

except Exception as e:
    traceback.print_exc()
