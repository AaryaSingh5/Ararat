from std.python import Python

struct ServiceLauncher:
    """
    Infrastructure Layer: Handles the execution of external service instances.
    Enables Ararat to orchestrate Docker, Singularity, and Local processes.
    Supports services running across heterogeneous compute continuum execution environments.
    """
    
    def __init__(out self):
        pass

    def launch_container(mut self, platform: String, image: String, params: String) raises -> String:
        """
        Launches a service safely using argument lists without shell=True to prevent command injection.
        Captures and returns a trimmed stdout summary for control-plane provenance.
        """
        var subprocess = Python.import_module("subprocess")
        var shlex = Python.import_module("shlex")
        var shutil = Python.import_module("shutil")
        var builtins = Python.import_module("builtins")
        var sys = Python.import_module("sys")

        print("   [Launcher] Initializing " + platform + " instance: " + image)
        
        var cmd_list = builtins.list()
        if platform == "docker":
            cmd_list.append("docker")
            cmd_list.append("run")
            cmd_list.append("--rm")
            cmd_list.append(image)
        elif platform == "singularity" or platform == "apptainer":
            var sing_bin = shutil.which("singularity")
            var app_bin = shutil.which("apptainer")
            if sing_bin is not None:
                cmd_list.append("singularity")
            elif app_bin is not None:
                cmd_list.append("apptainer")
            else:
                cmd_list.append("singularity")
            cmd_list.append("run")
            cmd_list.append(image)
        else:
            cmd_list.append(sys.executable)
            cmd_list.append(image)
            
        if params != "":
            var param_args = shlex.split(params)
            for i in range(len(param_args)):
                cmd_list.append(param_args[i])

        var max_retries = 3
        var attempt = 0
        var success = False
        var captured_out = String("")
        
        while attempt < max_retries and not success:
            attempt += 1
            try:
                if attempt > 1:
                    print("   [Launcher] Retry attempt " + String(attempt) + "/" + String(max_retries) + " for " + image)
                var proc = subprocess.run(cmd_list, shell=False, check=True, capture_output=True, text=True)
                var py_str = proc.stdout.strip()
                var py_out = String(py_str)
                if py_out != "":
                    print(py_out)
                captured_out = String(py_str[:256])
                print("   [Launcher] Service execution completed successfully.")
                success = True
            except err:
                if attempt == max_retries:
                    print("   [Launcher] ERROR: All " + String(max_retries) + " attempts failed for " + image + ": " + String(err))
                    raise Error(String(err))
        return captured_out



    def exec_shell_script(mut self, script_path: String) raises:
        """
        Executes a standalone research script safely without shell injection.
        """
        var subprocess = Python.import_module("subprocess")
        var builtins = Python.import_module("builtins")
        var sys = Python.import_module("sys")

        print("   [Launcher] Executing Script: " + script_path)
        var cmd_list = builtins.list()
        if script_path.endswith(".py"):
            cmd_list.append(sys.executable)
            cmd_list.append(script_path)
        elif script_path.endswith(".sh"):
            cmd_list.append("bash")
            cmd_list.append(script_path)
        else:
            cmd_list.append(script_path)

        subprocess.run(cmd_list, shell=False, check=True)

