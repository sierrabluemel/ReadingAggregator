from datetime import datetime, timedelta
from generator_controller import *
from generators import *

bath1 = Bath('S000102', 'ASRL1::INSTR', status=0, expectedStatus=1)
bath2 = Bath('S000103', 'ASRL2::INSTR', status=0, expectedStatus=0)

baths = [bath1, bath2]

# identify_baths tests
def test_identify_baths_type_is_dict():
    assert type(identify_baths()) == dict

# get_baths_status tests
def test_get_baths_status_type_is_dict():
    assert type(get_baths_status(baths)) == dict

# setup_baths tests
def test_setup_baths_type_is_dict():
    assert type(setup_baths()) == dict

# check_status tests
def test_check_status_turn_on_bath1():
    assert check_status(baths) == [bath1.generatorID]

def test_check_status_turn_off_bath2():
    bath1.status = 1
    bath2.status = 1
    assert check_status(baths) == [bath2.generatorID]

def test_check_status_turn_on_bath1_and_bath2():
    bath1.status = 0
    bath1.expectedStatus = 1
    bath2.status = 0
    bath2.expectedStatus = 1
    assert check_status(baths) == [bath1.generatorID, bath2.generatorID]

def test_check_status_turn_off_bath1_and_bath2():
    bath1.status = 1
    bath1.expectedStatus = 0
    bath2.status = 1
    bath2.expectedStatus = 0
    assert check_status(baths) == [bath1.generatorID, bath2.generatorID]

# check_if_in_time_range tests
now = datetime.now()

def test_check_if_in_time_range_in():
    assert check_if_in_time_range(now-timedelta(seconds=3), now+timedelta(seconds=3), now) == True

def test_check_if_in_time_range_before():
    assert check_if_in_time_range(now+timedelta(seconds=3), now+timedelta(seconds=6), now) == False

def test_check_if_in_time_range_after():
    assert check_if_in_time_range(now-timedelta(seconds=6), now-timedelta(seconds=3), now) == False