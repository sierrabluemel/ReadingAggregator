"""
PolySciBath (logging-enabled)
"""

from __future__ import annotations

import enum
import socket
import threading
import logging
from dataclasses import dataclass
import time
from typing import Optional, Tuple

try:
    import serial
except ImportError:
    serial = None

logger = logging.getLogger("PolySciBath")
logger.addHandler(logging.NullHandler())


class PropertyName(enum.Enum):
    SET_POINT_TEMPERATURE = "SetPointTemperature"
    UNITS_OF_OPERATION = "UnitsOfOperation"
    INTERNAL_TEMPERATURE = "InternalTemperature"
    EXTERNAL_TEMPERATURE = "ExternalTemperature"
    OPERATING_STATUS = "OperatingStatus"
    HIGH_ALARM_SETTING = "HighAlarmSetting"
    LOW_ALARM_SETTING = "LowAlarmSetting"
    PUMP_SPEED = "PumpSpeed"
    POWER_STATUS = "PowerStatus"
    ALARM_STATUS = "AlarmStatus"
    AUTO_COOL_SET_POINT = "AutoCoolSetPoint"
    FIRMWARE_VERSION = "FirmwareVersion"


class ErrorType(enum.Enum):
    NONE = "None"
    TRANSPORT = "TransportError"
    TIMEOUT = "TimeoutError"
    PROTOCOL = "ProtocolError"
    INVOCATION = "InvocationError"


@dataclass
class Result:
    success: bool
    error_type: ErrorType = ErrorType.NONE
    error_message: str = ""
    value: Optional[str] = None


class _BaseTransport:
    def open(self): raise NotImplementedError
    def close(self): raise NotImplementedError
    def send(self, data: bytes, timeout: float): raise NotImplementedError
    def receive(self, timeout: float) -> bytes: raise NotImplementedError


class _SerialTransport(_BaseTransport):
    def __init__(self, device: str, rs485_address: Optional[str] = None):
        if serial is None:
            raise RuntimeError("pyserial required for serial transport")
        self._device = device
        self._rs485_address = rs485_address
        self._ser = None
        self._lock = threading.Lock()

    def open(self):
        logger.debug("Opening serial port %s", self._device)
        self._ser = serial.Serial(
            port=self._device,
            baudrate=9600,
            bytesize=serial.EIGHTBITS,
            stopbits=serial.STOPBITS_ONE,
            parity=serial.PARITY_NONE,
            timeout=5,
            write_timeout=5,
            xonxoff=False,
            rtscts=False,
            dsrdtr=False,
        )

    def close(self):
        logger.debug("Closing serial port %s", self._device)
        if self._ser and self._ser.is_open:
            self._ser.close()
        self._ser = None

    def send(self, data: bytes, timeout: float):
        if not self._ser or not self._ser.is_open:
            raise IOError("Serial port not open")
        logger.debug("Serial send (%s): %r", self._device, data)
        with self._lock:
            self._ser.write(data)

    def receive(self, timeout: float) -> bytes:
        if not self._ser or not self._ser.is_open:
            raise IOError("Serial port not open")
        with self._lock:
            self._ser.timeout = timeout
            data = self._ser.read_until(b"\r")
        logger.debug("Serial recv (%s): %r", self._device, data)
        if not data:
            raise TimeoutError("Serial receive timeout")
        return data

class _UDPDispatcher:
    """Singleton that owns port 1026 and routes responses to waiting transports."""
    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._sock = None
                cls._instance._waiter = None
                cls._instance._waiter_lock = threading.Lock()
                cls._instance._start()
        return cls._instance

    def _start(self):
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("", 1026))
        self._sock.settimeout(0.1)
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        while True:
            try:
                data, addr = self._sock.recvfrom(4096)
                with self._waiter_lock:
                    if self._waiter:
                        self._waiter.put(data)
            except socket.timeout:
                continue
            except Exception as e:
                logger.debug("Dispatcher recv error: %s", e)

    def send(self, data: bytes, host: str, timeout: float) -> bytes:
        import queue
        q = queue.Queue()
        with self._waiter_lock:
            self._waiter = q
        try:
            self._sock.sendto(data, (host, 1024))
            try:
                return q.get(timeout=timeout)
            except queue.Empty:
                raise TimeoutError("UDP receive timeout")
        finally:
            with self._waiter_lock:
                self._waiter = None

class _UDPTransport(_BaseTransport):
    CONTROLLER_COMMAND_PORT = 1024

    def __init__(self, host: str):
        self._host = host
        self._dispatcher = None
        self._lock = threading.Lock()

    def open(self):
        logger.debug("Opening UDP transport host=%s", self._host)
        self._dispatcher = _UDPDispatcher()

    def close(self):
        logger.debug("Closing UDP transport")
        self._dispatcher = None

    def send(self, data: bytes, timeout: float):
        # Store data for combined send/receive
        if not self._dispatcher:
            raise IOError("UDP transport not open")
        self._pending = (data, timeout)
        logger.debug("UDP queued send to %s: %r", self._host, data)

    def receive(self, timeout: float) -> bytes:
        if not self._dispatcher:
            raise IOError("UDP transport not open")
        data, t = self._pending
        logger.debug("UDP send+recv to %s:%d: %r", self._host, self.CONTROLLER_COMMAND_PORT, data)
        result = self._dispatcher.send(data, self._host, t)
        logger.debug("UDP recv from %s: %r", self._host, result)
        if not isinstance(result, bytes) or len(result) == 0:
            raise TimeoutError("UDP receive timeout (empty)")
        return result


class Controller:
    RS485_PREFIX = "@001"

    PROPERTY_MAP = {
        PropertyName.SET_POINT_TEMPERATURE: ("RS", "SS"),
        PropertyName.UNITS_OF_OPERATION: ("RU", None),
        PropertyName.INTERNAL_TEMPERATURE: ("RT", None),
        PropertyName.EXTERNAL_TEMPERATURE: ("RR", None),
        PropertyName.OPERATING_STATUS: ("RO", "SO"),
        PropertyName.HIGH_ALARM_SETTING: ("RH", "SH"),
        PropertyName.LOW_ALARM_SETTING: ("RL", "SL"),
        PropertyName.PUMP_SPEED: ("RM", "SM"),
        PropertyName.POWER_STATUS: ("RW", "SW"),
        PropertyName.ALARM_STATUS: ("RF", None),
        PropertyName.AUTO_COOL_SET_POINT: ("RA", None),
        PropertyName.FIRMWARE_VERSION: ("RB", None),
    }

    def __init__(self, transport: _BaseTransport, timeout: float=5.0, password: str='', rs485: bool=False):
        self._transport = transport
        self._timeout = timeout
        self._password = password or None
        self._rs485 = rs485
        self._lock = threading.Lock()

    @classmethod
    def connect(cls, address: str, timeout: float=2.0, password: str='') -> Tuple[Result, Optional["Controller"]]:
        logger.info("Connecting to controller at %s (timeout=%s)", address, timeout)

        if not address:
            return Result(False, ErrorType.INVOCATION, "Missing address"), None
        if timeout <= 0:
            return Result(False, ErrorType.INVOCATION, "Timeout must be > 0"), None

        try:
            if address.startswith("udp://"):
                host = address[6:]
                transport = _UDPTransport(host)
                rs485 = False
            elif ":" in address and not address.startswith("/"):
                host, _ = address.split(":")
                transport = _UDPTransport(host)
                rs485 = False
            elif address[0].isdigit():
                transport = _UDPTransport(address)
                rs485 = False
            else:
                rs485 = False
                if address.startswith("@"):
                    prefix, dev = address.split(":", 1)
                    rs485 = True
                    Controller.RS485_PREFIX = prefix
                    transport = _SerialTransport(dev)
                else:
                    transport = _SerialTransport(address)

            transport.open()
            ctrl = cls(transport, timeout, password, rs485)
            logger.info("Connected successfully")
            return Result(True), ctrl

        except Exception as e:
            logger.exception("Connection failed")
            return Result(False, ErrorType.TRANSPORT, str(e)), None

    def disconnect(self) -> Result:
        logger.info("Disconnecting controller")
        try:
            self._transport.close()
            return Result(True)
        except Exception as e:
            logger.exception("Disconnect failed")
            return Result(False, ErrorType.TRANSPORT, str(e))

    def get(self, property_name: PropertyName) -> Result:
        logger.debug("GET %s", property_name)
        if property_name not in self.PROPERTY_MAP:
            return Result(False, ErrorType.INVOCATION, "Unknown property")

        get_code, _ = self.PROPERTY_MAP[property_name]
        if get_code is None:
            return Result(False, ErrorType.INVOCATION, "Property is write-only")

        try:
            cmd = self._build_command(get_code, None)
        except Exception as e:
            logger.exception("Build GET failed")
            return Result(False, ErrorType.INVOCATION, f"Build GET failed: {e}")

        try:
            with self._lock:
                self._transport.send(cmd, self._timeout)
                raw = self._transport.receive(self._timeout)
        except TimeoutError as e:
            logger.warning("GET timeout: %s", e)
            return Result(False, ErrorType.TIMEOUT, str(e))
        except Exception as e:
            logger.exception("GET transport error")
            return Result(False, ErrorType.TRANSPORT, str(e))

        try:
            value = self._parse_response(raw, expect_value=True)
            logger.debug("GET %s -> %s", property_name, value)
            return Result(True, value=value)
        except Exception as e:
            logger.exception("GET protocol error")
            return Result(False, ErrorType.PROTOCOL, f"Parse GET failed: {e}")

    def set(self, property_name: PropertyName, value: str) -> Result:
        logger.debug("SET %s = %s", property_name, value)
        if property_name not in self.PROPERTY_MAP:
            return Result(False, ErrorType.INVOCATION, "Unknown property")

        _, set_code = self.PROPERTY_MAP[property_name]
        if set_code is None:
            return Result(False, ErrorType.INVOCATION, "Property is read-only")

        if not isinstance(value, str) or value == "":
            return Result(False, ErrorType.INVOCATION, "Invalid value")

        try:
            cmd = self._build_command(set_code, value)
        except Exception as e:
            logger.exception("Build SET failed")
            return Result(False, ErrorType.INVOCATION, f"Build SET failed: {e}")
        
        is_power_off = (property_name == PropertyName.OPERATING_STATUS and value == '0')

        try:
            with self._lock:
                self._transport.send(cmd, self._timeout)
                # if is_power_off:
                #     logger.debug("SET power-off: not waiting for response")
                #     time.sleep(5)
                #     return Result(True, value=value)
                raw = self._transport.receive(self._timeout)
        except TimeoutError as e:
            logger.warning("SET timeout: %s", e)
            return Result(False, ErrorType.TIMEOUT, str(e))
        except Exception as e:
            logger.exception("SET transport error")
            return Result(False, ErrorType.TRANSPORT, str(e))

        try:
            self._parse_response(raw, expect_value=False)
            logger.debug("SET %s succeeded", property_name)
            return Result(True, value=value)
        except Exception as e:
            logger.exception("SET protocol error")
            return Result(False, ErrorType.PROTOCOL, f"Parse SET failed: {e}")

    def _build_command(self, code: str, value: Optional[str]) -> bytes:
        pw_string = ''
        if self._password:
            pw_string = f'P{self._password}'
        if value is None:
            cmd = code
        else:
            cmd = f"{code}{value}{pw_string}"

        if self._rs485:
            cmd = f"{self.RS485_PREFIX}{cmd}"

        wire = (cmd + "\r").encode("ascii")
        logger.debug("Built command: %r", wire)
        return wire

    def _parse_response(self, raw: bytes, expect_value: bool) -> str:
        if not isinstance(raw, bytes):
            raise ValueError(f"Expected bytes response, got {type(raw)}: {raw!r}")
        if len(raw) == 0:
            if expect_value:
                raise ValueError("Empty response")
            return ""
        
        text = raw.decode("ascii", errors="replace").strip("\r")
        logger.debug("Parsing response: %r -> %r", raw, text)

        if text == "!":
            if expect_value:
                raise ValueError("Expected value but got success-only response")
            return ""

        if text == "?":
            raise ValueError("Controller returned error (?)")

        if expect_value:
            return text

        raise ValueError(f"Unexpected response: {text}")