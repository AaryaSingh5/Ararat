from std.collections import Optional

struct Node(Copyable, Movable):
    var id: Int
    var node_type: String # "SDN", "EDGE", "FOG", "CLOUD", "CLIENT"
    var cpu_capacity: Float64
    var memory_capacity: Float64
    var available_cpu: Float64
    var available_memory: Float64
    var idle_power_w: Float64
    var peak_power_w: Float64
    var pue: Float64
    var carbon_intensity: Float64
    var unit_cpu_cost: Float64
    
    def __init__(
        out self,
        id: Int,
        node_type: String,
        cpu: Float64,
        memory: Float64,
        idle_power_w: Float64 = 0.0,
        peak_power_w: Float64 = 0.0,
        pue: Float64 = 1.0,
        carbon_intensity: Float64 = 0.0,
        unit_cpu_cost: Float64 = 0.0
    ):
        self.id = id
        self.node_type = node_type
        self.cpu_capacity = cpu
        self.memory_capacity = memory
        self.available_cpu = cpu
        self.available_memory = memory
        self.idle_power_w = idle_power_w
        self.peak_power_w = peak_power_w
        self.pue = pue
        self.carbon_intensity = carbon_intensity
        self.unit_cpu_cost = unit_cpu_cost

    def __copyinit__(out self, other: Self):
        self.id = other.id
        self.node_type = other.node_type
        self.cpu_capacity = other.cpu_capacity
        self.memory_capacity = other.memory_capacity
        self.available_cpu = other.available_cpu
        self.available_memory = other.available_memory
        self.idle_power_w = other.idle_power_w
        self.peak_power_w = other.peak_power_w
        self.pue = other.pue
        self.carbon_intensity = other.carbon_intensity
        self.unit_cpu_cost = other.unit_cpu_cost

    def __moveinit__(out self, owned other: Self):
        self.id = other.id
        self.node_type = other.node_type^
        self.cpu_capacity = other.cpu_capacity
        self.memory_capacity = other.memory_capacity
        self.available_cpu = other.available_cpu
        self.available_memory = other.available_memory
        self.idle_power_w = other.idle_power_w
        self.peak_power_w = other.peak_power_w
        self.pue = other.pue
        self.carbon_intensity = other.carbon_intensity
        self.unit_cpu_cost = other.unit_cpu_cost

    def copy(self) -> Self:
        var res = Node(
            self.id,
            self.node_type,
            self.cpu_capacity,
            self.memory_capacity,
            self.idle_power_w,
            self.peak_power_w,
            self.pue,
            self.carbon_intensity,
            self.unit_cpu_cost
        )
        res.available_cpu = self.available_cpu
        res.available_memory = self.available_memory
        return res^

    def is_active(self) -> Bool:
        """Returns True if at least one service currently occupies CPU capacity on this node."""
        return self.available_cpu < self.cpu_capacity

    def current_power_w(self) -> Float64:
        """
        Computes current host power draw (W) using a PUE-scaled linear utilization model:
        P(n, u) = PUE * (P_idle + (P_peak - P_idle) * u) when active, and 0.0 in standby.
        """
        if not self.is_active() or self.cpu_capacity <= 0.0:
            return 0.0
        var util = (self.cpu_capacity - self.available_cpu) / self.cpu_capacity
        var dynamic_w = self.peak_power_w - self.idle_power_w
        return self.pue * (self.idle_power_w + (dynamic_w * util))

    def carbon_rate_g_per_hr(self) -> Float64:
        """Computes operational carbon emission rate (gCO2e/h) from current host power."""
        return (self.current_power_w() / 1000.0) * self.carbon_intensity

    def display(mut self):
        print("Node ID:", self.id, "Type:", self.node_type, "CPU Capacity:", self.cpu_capacity, "Available CPU:", self.available_cpu)
