from datetime import datetime
import pyvisa

rm = pyvisa.ResourceManager()
termination = '\r'

class Generator():
    def __init__(self, generatorID: str, pyvisaInstrument: str, status: int=0, expectedStatus: int=0, identifyCommand: str='', termination: str='\n', timeout: int=1500) -> None:
        self._status = status
        self._expectedStatus = expectedStatus
        self._generatorID = generatorID
        self._pyvisaInstrument = pyvisaInstrument
        self._identifyCommand = identifyCommand
        self.termination = termination
        self.timeout = timeout

    @property
    def status(self):
        return self._status
    
    @status.setter
    def status(self, newStatus: int):
        if type(newStatus) != int:
            self._status = newStatus
        elif newStatus < 0 or newStatus > 1:
            exceptionMessage = f'Status can only be 1 or 0, not {newStatus}'
            raise Exception(exceptionMessage)
        else:
            self._status = newStatus
    
    @property
    def expectedStatus(self):
        return self._expectedStatus
    
    @expectedStatus.setter
    def expectedStatus(self, newExpectedStatus):
        if type(newExpectedStatus) != int:
            self._expectedStatus = newExpectedStatus
        elif newExpectedStatus < 0 or newExpectedStatus > 1:
            exceptionMessage = f'Status can only be 1 or 0, not {newExpectedStatus}'
            raise Exception(exceptionMessage)
        else:
            self._expectedStatus = newExpectedStatus

        
    @property
    def generatorID(self):
        return self._generatorID
    
    @generatorID.setter
    def generatorID(self, newGeneratorID: str):
        if type(newGeneratorID) == str:
            self._generatorID = newGeneratorID
        else:
            raise AttributeError('Generator.generatorID must be a str')
        
    @property
    def pyvisaInstrument(self):
        return self._pyvisaInstrument
    
    @pyvisaInstrument.setter
    def pyvisaInstrument(self, newInstrument: str):
        if type(newInstrument) == str:
            inst = rm.open_resource(newInstrument)
            inst.timeout = self.timeout
            inst.read_termination = self.termination
            inst.write_termination = self.termination
            self._pyvisaInstrument = inst
        else:
            raise AttributeError('Generator.pyvisaInstrument must be a str')
        
    @property
    def identifyCommand(self):
        return self._identifyCommand
    
    @identifyCommand.setter
    def identifyCommand(self, newCommand: str):
        if type(newCommand) == str:
            self._identifyCommand = newCommand
        else:
            raise AttributeError('Generator.identifyCommand must be a str')

class Bath(Generator):
    def __init__(self, generatorID: str, pyvisaInstrument: str, status: int=0, expectedStatus: int=0, reading: float=0.0, referenceReading: float=0.0, startTime: datetime=None, endTime: datetime=None):
        super().__init__(generatorID=generatorID, pyvisaInstrument=pyvisaInstrument, status=status, expectedStatus=expectedStatus, identifyCommand='RH', termination='\r')
        self._reading = reading
        self._referenceReading = referenceReading
        self.startTime = startTime
        self.endTime = endTime

    @property
    def referenceReading(self):
        return self._referenceReading
    
    @referenceReading.setter
    def referenceReading(self, newReferenceReading: float):
        if type(newReferenceReading) == float:
            self._referenceReading = newReferenceReading
        else:
            raise AttributeError('Bath.referenceReading must be a float')

    @property
    def reading(self):
        return self._reading
    
    @reading.setter
    def reading(self, newReading: float):
        if type(newReading) == float:
            self._reading = newReading
        else:
            raise AttributeError('Bath.reading must be a float')
        
    def getStatus(self) -> str|int:
        status = self.query('RO')

        while True:
            try:
                status = int(status)
                break
            except ValueError:
                status = self.query('RO')

        self.status = status
        return self.status
    
    def toggle(self) -> int|None:
        toggledTo = None
        if self.status == 1:
            self.query('SO0')
            toggledTo = 0
        elif self.status == 0:
            self.query('SO1')
            toggledTo = 1
        return toggledTo
    
    def query(self, queryString: str) -> str:
        with rm.open_resource(self.pyvisaInstrument) as inst:
            inst.timeout = self.timeout
            inst.write_termination = self.termination
            inst.read_termination = self.termination
            if queryString.startswith('R'):
                while True:
                    try:
                        query = inst.query(queryString)
                        break
                    except pyvisa.errors.VisaIOError:
                        continue
            else:
                query = inst.write(queryString)
                try:
                    inst.read()
                except pyvisa.errors.VisaIOError:
                    pass
            return query

    def setCorrectStatus(self) -> None:
        self.getStatus()
        if self.status != self.expectedStatus:
            self.toggle()
