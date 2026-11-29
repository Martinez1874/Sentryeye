#!/bin/bash
# Presenta la memoria USB al coche por el USB-C de la Pi (modo «g_mass_storage»).
IMG=/backingfiles/cam_disk.bin
modprobe -r g_mass_storage 2>/dev/null
sleep 1
exec modprobe g_mass_storage file=$IMG removable=1 ro=0 stall=0 iSerialNumber=SENTRYEYE1
