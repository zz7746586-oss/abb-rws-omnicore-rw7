"""本地演示四元数转欧拉角，不连接控制器。"""

from math import sqrt

from rws_omnicore_rw7 import RWSClient

if __name__ == "__main__":
    half = sqrt(0.5)
    angles = RWSClient.quaternion_to_euler(half, 0, 0, half)
    print("Rz, Ry, Rx (°) =", [round(angle, 3) for angle in angles])
