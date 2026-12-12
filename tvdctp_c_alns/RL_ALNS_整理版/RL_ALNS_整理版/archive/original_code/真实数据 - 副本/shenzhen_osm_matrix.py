# shenzhen_osm_matrix.py
import numpy as np
import osmnx as ox
import networkx as nx

def build_shenzhen_drive_graph():
    # 深圳市路网（drive：机动车道路）
    G = ox.graph_from_place("Shenzhen, Guangdong, China", network_type="drive")
    # 可选：加速/更稳（简化拓扑、补全边长度等通常已具备 length）
    G = ox.add_edge_speeds(G)
    G = ox.add_edge_travel_times(G)
    return G

def compute_road_distance_matrix(G, node_id_order, nodes_lonlat):
    """
    node_id_order: 你的 PDPTW JSON 里 nodes 的 id 顺序（list[int]）
    nodes_lonlat:  dict[id] = (lon, lat)  注意：OSMnx nearest_nodes 需要 (X=lon, Y=lat)
    return: (N,N) numpy array，单位：千米
    """

    # 1) 将每个“业务节点”吸附到路网最近节点
    osm_nodes = []
    for nid in node_id_order:
        lon, lat = nodes_lonlat[nid]
        osm_n = ox.distance.nearest_nodes(G, X=lon, Y=lat)  # nearest_nodes
        osm_nodes.append(osm_n)

    N = len(osm_nodes)
    D = np.full((N, N), np.inf, dtype=np.float64)

    # 2) 多源最短路：对每个 i 做一次 Dijkstra（weight='length'，单位米）
    for i in range(N):
        lengths = nx.single_source_dijkstra_path_length(G, osm_nodes[i], weight="length")
        for j in range(N):
            D[i, j] = float(lengths.get(osm_nodes[j], np.inf)) / 1000
        D[i, i] = 0.0

    return D
