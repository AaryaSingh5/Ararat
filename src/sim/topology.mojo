from src.core.node import Node
from src.core.link import Link
from std.collections import List

struct EuropeanCoreTopology:
    """
    Implementation of the European Core Network Topology benchmark.
    Consists of 12 Nodes and 18 bi-directional Links.
    """
    var nodes: List[Node]
    var links: List[Link]
    
    def __init__(out self):
        self.nodes = List[Node]()
        self.links = List[Link]()
        self.initialize_nodes()
        self.initialize_links()
        
    def initialize_nodes(mut self):
        # 12 major European cities (Node IDs: 0 to 11)
        var cities = List[String]()
        cities.append("London")
        cities.append("Paris")
        cities.append("Amsterdam")
        cities.append("Berlin")
        cities.append("Vienna")
        cities.append("Warsaw")
        cities.append("Prague")
        cities.append("Zurich")
        cities.append("Milan")
        cities.append("Madrid")
        cities.append("Rome")
        cities.append("Frankfurt")

        # 2023 EEA country-level GHG electricity intensity benchmarks (gCO2e/kWh)
        # with national equivalents for UK (175) and Switzerland (30)
        var carbon = List[Float64]()
        carbon.append(175.0)  # London (UK)
        carbon.append(50.0)   # Paris (France)
        carbon.append(263.0)  # Amsterdam (Netherlands)
        carbon.append(329.0)  # Berlin (Germany)
        carbon.append(85.0)   # Vienna (Austria)
        carbon.append(614.0)  # Warsaw (Poland)
        carbon.append(440.0)  # Prague (Czechia)
        carbon.append(30.0)   # Zurich (Switzerland)
        carbon.append(225.0)  # Milan (Italy)
        carbon.append(176.0)  # Madrid (Spain)
        carbon.append(225.0)  # Rome (Italy)
        carbon.append(329.0)  # Frankfurt (Germany)

        # Representative regional PoP unit CPU cost (Tier-1 metro hubs higher than secondary PoPs)
        var costs = List[Float64]()
        costs.append(0.08)  # London
        costs.append(0.07)  # Paris
        costs.append(0.06)  # Amsterdam
        costs.append(0.05)  # Berlin
        costs.append(0.04)  # Vienna
        costs.append(0.02)  # Warsaw
        costs.append(0.02)  # Prague
        costs.append(0.07)  # Zurich
        costs.append(0.04)  # Milan
        costs.append(0.03)  # Madrid
        costs.append(0.04)  # Rome
        costs.append(0.08)  # Frankfurt

        for i in range(len(cities)):
            # Initializing regional PoPs with uniform compute specs (100 CPU, 1GB RAM)
            # and representative rack TDP/PUE/cost profiles (100W idle, 300W peak, PUE 1.25)
            self.nodes.append(
                Node(i, cities[i], 100.0, 1024.0, 100.0, 300.0, 1.25, carbon[i], costs[i])
            )
            
    def initialize_links(mut self):
        # Default research parameters for the topology
        var bw = 10000.0 # 10,000 Mbps (10 Gbps) bandwidth
        var lat = 10.0   # 10.0 ms average latency
        
        # Defining 18 primary links (IDs correspond to cities list)
        self.add_link(0, 1, bw, lat)  # London-Paris
        self.add_link(1, 2, bw, lat)  # Paris-Amsterdam
        self.add_link(1, 9, bw, lat)  # Paris-Madrid
        self.add_link(1, 7, bw, lat)  # Paris-Zurich
        self.add_link(2, 3, bw, lat)  # Amsterdam-Berlin
        self.add_link(3, 5, bw, lat)  # Berlin-Warsaw
        self.add_link(3, 6, bw, lat)  # Berlin-Prague
        self.add_link(3, 11, bw, lat) # Berlin-Frankfurt
        self.add_link(11, 7, bw, lat) # Frankfurt-Zurich
        self.add_link(11, 6, bw, lat) # Frankfurt-Prague
        self.add_link(6, 4, bw, lat)  # Prague-Vienna
        self.add_link(6, 5, bw, lat)  # Prague-Warsaw
        self.add_link(4, 5, bw, lat)  # Vienna-Warsaw
        self.add_link(4, 8, bw, lat)  # Vienna-Milan
        self.add_link(7, 8, bw, lat)  # Zurich-Milan
        self.add_link(8, 10, bw, lat) # Milan-Rome
        self.add_link(9, 0, bw, lat)  # Madrid-London
        self.add_link(10, 11, bw, lat)# Rome-Frankfurt

    def add_link(mut self, src: Int, dest: Int, bw: Float64, lat: Float64):
        # Each 'link' in the topology is bi-directional
        self.links.append(Link(src, dest, bw, lat, 0.002, 0.005))
        self.links.append(Link(dest, src, bw, lat, 0.002, 0.005))

    def display_status(mut self):
        print("European Core Topology Summary:")
        print(" - Nodes Loaded: ", len(self.nodes))
        print(" - Active Bi-directional Links: ", len(self.links))
