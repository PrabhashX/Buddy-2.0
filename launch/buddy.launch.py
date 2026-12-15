from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node

def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument("panel",default_value="true",description="Start the local HDMI operator panel"),
        Node(package="buddy_robot",executable="buddy_core",name="buddy_core",output="screen"),
        Node(package="buddy_robot",executable="buddy_panel",name="buddy_panel",output="screen",
             condition=IfCondition(LaunchConfiguration("panel"))),
    ])
