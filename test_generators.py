from generators import *
import pytest

# Generator class tests
myGenerator = Generator(1, 'S000101', 'ASRL1::INSTR', 'RH')

# Generator.status tests
def test_generator_status_range_high():
    with pytest.raises(Exception):
        myGenerator.status = 10

def test_generator_status_range_low():
    with pytest.raises(Exception):
        myGenerator.status = -10

def test_generator_status_set():
    myGenerator.status = 0
    assert myGenerator.status == 0

# Generator.expectedStatus tests
def test_generator_expectedStatus_range_high():
    with pytest.raises(Exception):
        myGenerator.expectedStatus = 10

def test_generator_expectedStatus_range_low():
    with pytest.raises(Exception):
        myGenerator.expectedStatus = -10

def test_generator_expectedStatus_set():
    myGenerator.expectedStatus = 0
    assert myGenerator.expectedStatus == 0

# Generator.generatorID tests
def test_generator_generatorID_type():
    with pytest.raises(AttributeError):
        myGenerator.generatorID = 3

def test_generator_generatorID_set():
    myGenerator.generatorID = 'S000102'
    assert myGenerator.generatorID == 'S000102'

# Generator.pyvisaInstrument tests
def test_generator_pyvisaInstrument_type():
    with pytest.raises(AttributeError):
        myGenerator.pyvisaInstrument = 3

def test_generator_pyvisaIntrument_set():
    with pytest.raises(pyvisa.errors.VisaIOError):
        myGenerator.pyvisaInstrument = 'ASRL2::INSTR'

# Generator.identifyCommand tests
def test_generator_identifyCommand_type():
    with pytest.raises(AttributeError):
        myGenerator.identifyCommand = 3

def test_generator_identityCommand_set():
    myGenerator.identifyCommand = '*IDN?'
    assert myGenerator.identifyCommand == '*IDN?'

# Bath class tests
myBath = Bath('S000101', 'ASRL1::INSTR', 38.6, 38.8)

# Bath.reading tests
def test_bath_reading_type():
    with pytest.raises(AttributeError):
        myBath.reading = 'test'

def test_bath_reading_set():
    myBath.reading = 89.99
    assert myBath.reading == 89.99

# Bath.referenceReadingTest
def test_bath_referenceReading_type():
    with pytest.raises(AttributeError):
        myBath.referenceReading = 'test'

def test_bath_referenceReading_set():
    myBath.referenceReading = 89.99
    assert myBath.referenceReading == 89.99

