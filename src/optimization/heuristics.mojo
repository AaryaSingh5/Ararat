from src.core.node import Node
from src.core.link import Link
from src.core.service import Service
from std.collections import List

struct FineGrainedHeuristic:
    """
    Implements the Fine-Grained Heuristic for ARARAT.
    Targets polynomial-time execution for edge collaboration.
    """
    def __init__(out self):
        pass

    def score_node(
        self,
        node: Node,
        links: List[Link],
        lambda_w: Float64 = 0.5,
        mu_w: Float64 = 0.01
    ) -> Float64:
        """
        Computes the link-aware placement utility score S(n) for a candidate host.
        Uses outgoing directed links (link.source_id == node.id) so bi-directional spans
        are counted exactly once per span.
        """
        var incident_link_count: Int = 0
        var total_link_latency: Float64 = 0.0
        var total_link_bandwidth: Float64 = 0.0

        for j in range(len(links)):
            var link = links[j].copy()
            if link.source_id == node.id:
                incident_link_count += 1
                total_link_latency += link.latency
                total_link_bandwidth += link.bandwidth

        var avg_latency: Float64 = 1.0
        if incident_link_count > 0:
            avg_latency = total_link_latency / Float64(incident_link_count)

        var resource_capacity = node.available_cpu + (node.available_memory / 10.0)
        var latency_penalty = lambda_w * avg_latency
        var bandwidth_bonus = mu_w * total_link_bandwidth
        return resource_capacity - latency_penalty + bandwidth_bonus

    def allocate_service(
        self, 
        nodes: List[Node], 
        links: List[Link], 
        service: Service,
        lambda_w: Float64 = 0.5,
        mu_w: Float64 = 0.01
    ) -> Int:
        """
        Finds the optimal Edge node for a given service request.
        Incorporates available CPU, memory, link bandwidth, and interconnecting link latency.
        """
        var optimal_node_id: Int = -1
        var highest_score: Float64 = -1e9
        
        for i in range(len(nodes)):
            var node = nodes[i].copy()
            if node.node_type != "SDN" and node.node_type != "CLIENT":
                if node.available_cpu >= service.cpu_required and node.available_memory >= service.memory_required:
                    var current_score = self.score_node(node, links, lambda_w, mu_w)
                    if current_score > highest_score:
                        highest_score = current_score
                        optimal_node_id = node.id
        
        return optimal_node_id

    def calculate_serving_time(mut self, transmission_time: Float64, processing_time: Float64) -> Float64:
        """
        Serving time is the sum of transmission and processing time.
        """
        return transmission_time + processing_time

def reserve_resources(mut nodes: List[Node], node_id: Int, service: Service) -> Bool:
    """
    Deducts CPU and memory required by a placed service from the target host node.
    """
    for i in range(len(nodes)):
        if nodes[i].id == node_id:
            if nodes[i].available_cpu >= service.cpu_required and nodes[i].available_memory >= service.memory_required:
                nodes[i].available_cpu -= service.cpu_required
                nodes[i].available_memory -= service.memory_required
                return True
            return False
    return False

struct CoarseGrainedHeuristic:
    """
    Implements the Coarse-Grained Heuristic for ARARAT.
    Provides a greedy, sub-optimal baseline for service placement.
    """
    def __init__(out self):
        pass

    def allocate_service(
        self, 
        nodes: List[Node], 
        service: Service
    ) -> Int:
        """
        Selects the node with the absolute highest available CPU capacity
        that satisfies both CPU and memory requirements.
        Ignores network distance and link costs.
        """
        var best_node_id: Int = -1
        var max_cpu: Float64 = -1.0
        
        for i in range(len(nodes)):
            var node = nodes[i].copy()
            if node.node_type != "SDN" and node.node_type != "CLIENT":
                if node.available_cpu >= service.cpu_required and node.available_memory >= service.memory_required:
                    if node.available_cpu > max_cpu:
                        max_cpu = node.available_cpu
                        best_node_id = node.id
        
        return best_node_id
