import os
import sys
import traceback

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, 'win'))

import libusb_package
import usb.core

backend = libusb_package.get_libusb1_backend()
originalFind = usb.core.find


def findWithBackend(*args, **kwargs):
    kwargs.setdefault('backend', backend)
    return originalFind(*args, **kwargs)


usb.core.find = findWithBackend

import fibre
import fibre.usbbulk_transport as ub
from fibre.utils import Logger

print('well known pairs:', [('%04x:%04x' % p) for p in ub.WELL_KNOWN_VID_PID_PAIRS])

dev = usb.core.find(idVendor=0x1209, idProduct=0x0d32)
print('found device:', dev.idVendor, dev.idProduct, 'bus', dev.bus, 'addr', dev.address)
try:
    print('serial:', dev.serial_number)
except Exception as exc:
    print('serial read failed:', exc)

logger = Logger(verbose=True)
try:
    transport = ub.USBBulkTransport(dev, logger)
    print('info:', transport.info())
    transport.init()
    print('init OK')
    print('out ep:', transport._out_ep, 'in ep:', transport._in_ep)
except Exception:
    print('--- init traceback ---')
    traceback.print_exc()
