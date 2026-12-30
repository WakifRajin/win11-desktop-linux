"""Pictures of the network pages with the made-up NetworkManager: shots.py OUT [light|dark] [WIDTHxHEIGHT] [page...]"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from fake_nm import FakeNM

BUS = FakeNM.bus()
NMX = FakeNM()
sys.argv[4:] = sys.argv[4:] or ["network", "wifi", "known-networks", "wifi-properties", "ethernet", "vpn", "vpn-properties", "hotspot", "airplane", "cellular", "proxy", "network-status", "data-usage",
                                "hardware", "network-reset"]
import gallery

gallery.main()
