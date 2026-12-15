from setuptools import setup

setup(name="buddy_robot",version="1.4.0",packages=["buddy"],
      data_files=[("share/ament_index/resource_index/packages",["resource/buddy_robot"]),
                  ("share/buddy_robot",["package.xml"]),
                  ("share/buddy_robot/launch",["launch/buddy.launch.py"])],
      description="Four-wheel interactive BUDDY robot",maintainer="BUDDY project team",
      maintainer_email="maintainers@example.invalid",license="LicenseRef-BUDDY-Project",
      entry_points={"console_scripts":["buddy_core=buddy.ros_nodes:core_main",
                                       "buddy_panel=buddy.ros_nodes:panel_main",
                                       "buddy=buddy.__main__:main"]},zip_safe=False)
