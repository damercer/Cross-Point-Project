// Pico_CrossPoint controller using mini red2 solderless breadboards with MCP4822 DAC
// 8/15/2026
#include "pico/stdlib.h"
#include <ADCInput.h>
#include "hardware/pwm.h"
#include <hardware/timer.h>
#include <hardware/irq.h>
#include <hardware/pio.h>
#include <hardware/dma.h>
#include "hardware/clocks.h"
#include <SPI.h>
#include "pico/multicore.h"
#include <FreqCountRP2.h>

#define ALARM_NUM 1
#define ALARM_IRQ TIMER_IRQ_1

uint8_t scopea[16384]; // 2 X 8192 analog input channels buffer
uint8_t scoped[8192]; // digital input buffer
byte AWGBuffer[8192];
uint16_t awgouta[4096]; // AWG A wave form buffer
uint16_t awgoutb[4096]; // AWG B wave form buffer

short led = 25;
short awgona;
short awgonb;
short awgtpa;
short awgtpb;
short randalow = 0;
short randahi = 4095;
short randblow = 0;
short randbhi = 4095;
short awgdata;
short awgres;
short awgval;
short smode;
long randNumber;
short n;
short m;
short xadr = 0;
short yadr = 0;
short cadr = 1;
short dadr = 7;
short swon = 0;
uint32_t tg;
short sync = 0;
short point = 0;
float Step;
unsigned int at, at2,  stReal;
short bmax=4096;
short amax=4096;
short bs=1024;
uint16_t tbs=2048;
uint16_t rbs=3072;
uint16_t fbs=4096;
uint16_t vbs=5120;
uint16_t sbs=6144;
uint16_t ebs=7168;
uint16_t gbs=8192;
short dy=1;
uint16_t ns=1024;
uint16_t ms=1024;

// Global hardware handlers
int dma_chan;
dma_channel_config dma_conf; // Moved to global so loop() can access it
PIO pio = pio0;
uint sm = 0;
uint offset; // Moved to global to manage state machine resets

// Explicit PIO program to sample pins into the RX FIFO
// It pulls exactly 5 bits from the configured input base pin
const uint16_t capture_program_instructions[] = {
    0x4008, // 0: in pins, 5  (Read exactly 5 pins)
};

const struct pio_program capture_program = {
    .instructions = capture_program_instructions,
    .length = 1,
    .origin = -1,
};

// Create the standard ADCInput object
ADCInput adc(26, 27, 28); // Start with just GPIO 26, A1

static void __not_in_flash_func(alarm_irq)(void) { // Use RAM for faster execution
// static void alarm_irq(void) {
  hw_clear_bits(&timer_hw->intr, 1u << ALARM_NUM);
  alarm_in_us_arm(at);
  if (awgona == 1){ // send data to DAC A
    if (n >= ns) n = 0;
    SPI.transfer16(awgouta[n]);
    n++;
  } else if (awgona == 2) {
    randNumber = random(randalow, randahi);
    randNumber = randNumber | 0b0001000000000000; // address DACA 2X REF MCP4822
    SPI.transfer16(randNumber);
  } else if (awgona == 3) {
    if (n >= ns) n = 0;
    awgval = (awgouta[n] << 8);
    gpio_put_masked(0x0FF00, awgval);
    n++;
  } else if (awgona == 4) {
    awgval = random(0, 255);
    awgval = (awgval << 8);
    gpio_put_masked(0x0FF00, awgval);
  } else {
    n = 0;
  }
  if (awgonb == 1) { // send data to DAC B
    if (m >= ms) m = 0;
    SPI.transfer16(awgoutb[m]);
    m++;
  } else if (awgonb == 2) {
    randNumber = random(randblow, randbhi);
    randNumber = randNumber | 0b1001000000000000; // address DACA 2X REF MCP4822
    SPI.transfer16(randNumber);
  } else if (awgonb == 3) {
    if (m >= ms) m = 0;
    awgval = (awgoutb[m] << 8);
    gpio_put_masked(0x0FF00, awgval);
    m++;
     } else if (awgonb == 4) {
    awgval = random(0, 255);
    awgval = (awgval << 8);
    gpio_put_masked(0x0FF00, awgval);
  } else {
    m = 0;
  }
}

static void alarm_in_us_arm(uint32_t delay_us) {
  uint64_t target = timer_hw->timerawl + delay_us;
  timer_hw->alarm[ALARM_NUM] = (uint32_t) target;
}

static void alarm_in_us(uint32_t delay_us) {
  hw_set_bits(&timer_hw->inte, 1u << ALARM_NUM);
  irq_set_exclusive_handler(ALARM_IRQ, alarm_irq);
  irq_set_enabled(ALARM_IRQ, true);
  alarm_in_us_arm(at);
}

void setup1() {
  at=20;
  awgona = 0; // default AWG A off
  awgonb = 0; // default AWG B off
  SPI.begin(true); // Start up SPI for DAC
  SPI.beginTransaction(SPISettings(25000000, MSBFIRST, SPI_MODE0));  
  randomSeed(1024);
  alarm_in_us(at);
}

void loop1() {
  
}
  
void setup() {
  
  Serial.begin(2000000);
  Serial.setTimeout(10); // 10ms timeout instead of 1000ms
  pinMode(led, OUTPUT);
  pinMode(0, OUTPUT); // common Clock input 
  pinMode(1, OUTPUT); // common Data input
  pinMode(2, OUTPUT); // common Reset input
  pinMode(3, OUTPUT); // CSD strobe for switch chip D 
  pinMode(4, OUTPUT); // CSE strobe for switch chip E 
  pinMode(5, OUTPUT); // CSC strobe for switch chip C
  pinMode(6, OUTPUT); // CSB strobe for switch chip B 
  pinMode(7, OUTPUT); // CSA strobe for switch chip A
  
  pinMode(16, OUTPUT); // InHib for ID comp switch chip
  pinMode(22, OUTPUT); // A for ID comp switch chip
  pinMode(21, OUTPUT); // B for ID comp switch chip
  pinMode(20, OUTPUT); // C for ID comp switch chip
  // preset cross point control lines
  digitalWrite(0, HIGH); // CLK input idles High
  delayMicroseconds(6); // Wait
  digitalWrite(2, HIGH); // Toggel Reset pin High
  delayMicroseconds(6); // Wait
  digitalWrite(2, LOW); // Reset input defaults Low
  digitalWrite(1, LOW); // Data input defaults Low
  digitalWrite(7, LOW); // Chip A Strobe input defaults Low
  digitalWrite(6, LOW); // Chip B Strobe input defaults Low
  digitalWrite(5, LOW); // Chip C Strobe input defaults Low
  digitalWrite(3, LOW); // Chip D Strobe input defaults Low
  digitalWrite(4, LOW); // Chip E Strobe input defaults Low
//
  digitalWrite(16, HIGH); // Default InHib High to turn off all switches
  digitalWrite(22, LOW); // Sw A Low
  digitalWrite(21, LOW); // Sw B Low
  digitalWrite(20, LOW); // Sw C Low
  
  analogWriteFreq(500);
  analogWriteRange(1000);
  
  //SPI.begin(true); // Start up SPI for DAC
  //SPI.beginTransaction(SPISettings(25000000, MSBFIRST, SPI_MODE0));  
  
  adc.setBuffers(4, 48);
  //adc.setBuffers(1, 8192);

  // 1. Initialize the physical hardware pads (GPIO 8 to 15)
  for(int i = 8; i <= 15; i++) {
    gpio_init(i);            // Initialize standard GPIO pad
    gpio_set_dir(i, GPIO_IN); // Set hardware-level direction to Input
    gpio_pull_down(i);        // Tie floating noise down to 0V (GND)
  }

  // 2. Claim resources and setup PIO
  offset = pio_add_program(pio, &capture_program);
  pio_sm_config c = pio_get_default_sm_config();
  sm_config_set_wrap(&c, offset, offset);
  
  sm_config_set_in_pins(&c, 8); 
  pio_sm_set_consecutive_pindirs(pio, sm, 8, 8, false); 
  sm_config_set_in_shift(&c, false, true, 8);
  // Set digital dma sample rate initially
  float clk_divider  = (float)clock_get_hz(clk_sys) / 500000.0;
  sm_config_set_clkdiv(&c, clk_divider );

  pio_sm_init(pio, sm, offset, &c);

  // 3. Configure the DMA engine (Global structure)
  dma_chan = dma_claim_unused_channel(true);
  dma_conf = dma_channel_get_default_config(dma_chan);
  
  channel_config_set_read_increment(&dma_conf, false); 
  channel_config_set_write_increment(&dma_conf, true);  
  channel_config_set_transfer_data_size(&dma_conf, DMA_SIZE_8); 
  channel_config_set_dreq(&dma_conf, pio_get_dreq(pio, sm, false));

  // Note: dma_channel_configure is moved entirely to loop() so it applies 
  // fresh pointers and counter limits on every trigger event.
} 

void loop() {
  
  int measa;
  int measb;
  int measc;
  int digmeas;
  int VDD;
  int SamplesCollected;
  char c, c2, dummy;
  uint32_t ta, TotalReal, StartReal;
  uint32_t HWfreq = 0;
  long st, st2, dt, dt2;
  st=480000; // default ADC sample rate
  dt=480000; // default digital sample rate
  awgres = 4095;
  awgval = 2048;
  smode = 0;
  at=20;
  int pwmf = 500;
  int pwid = 500;
  short Ain1;
  Ain1 = 26; // pin number for A1
  short Ain2;
  Ain2 = 27; // pin number for A2
  short Ain3;
  Ain3 = 28; // pin number for A3
  short Ain4;
  Ain4 = 29; // pin number for A4
  // Set digital dma sample rate initially
  float clk_divider; 
  //sm_config_set_clkdiv(&c, div);
  // Set up hardware frequency counter
  pinMode(11, INPUT);
  int FcountPin = 11;  // Must be odd-numbered.
  int FtimerMs = 1000;
  //FreqCountRP2.beginTimer(FcountPin, FtimerMs);

  digitalWrite(16, HIGH); // Default InHib High to turn off all switches
  
  while (true) { 
    if (Serial.available()){
      c=Serial.read();
      switch (c){
        case 'I': // read back FW Rev
          Serial.println ("Pi Pico Cross Point Mini Red2M");
          break;
        case 'J': // read hardware Freq counter
          if (FreqCountRP2.available()){
            HWfreq = FreqCountRP2.read();
          }
          Serial.println(HWfreq);
          break;
        case 'j': // Config hardware Freq counter
          // Set up hardware frequency counter
          c2 = Serial.read();
          if(c2=='p'){
            FcountPin = Serial.parseInt();  // Must be odd-numbered.
            pinMode(FcountPin, INPUT);
            FreqCountRP2.end();
            FreqCountRP2.beginTimer(FcountPin, FtimerMs);
          } else if(c2=='g'){
            FtimerMs = Serial.parseInt(); // gate time in mSec
            FreqCountRP2.end();
            FreqCountRP2.beginTimer(FcountPin, FtimerMs);
          } else if(c2=='o'){
            FreqCountRP2.end();
            HWfreq = 0;
          }
          //Serial.println(FcountPin);
          //Serial.println(FtimerMs);
          break;
        case 'T': // change the AWG value of at in uSec both channels must be same rate
          at2 = Serial.parseInt();
          if(at2>0){
            at=at2;
          }
          break;
        case 'N': // change number of AWG A samples 
          ns = Serial.parseInt();
          if(ns>bmax){
            ns=bmax;
          }
          break;
        case 'M': // change number of AWG B samples 
          ms = Serial.parseInt();
          if(ms>bmax){
            ms=bmax;
          }
          break;
        case 'L': // load AWG A Buffer data
          while (Serial.available() > 0) {
            dummy = Serial.read();
          // This will block until 2 * ns bytes arrive OR 10ms pass without data
          // Cast the int16_t array pointer to a byte pointer for readBytes
            int bytesRead = Serial.readBytes((byte*)awgouta, ns*2);
          // address DACA 2X REF MCP4822
          }
          break;
        case 'l': // load AWG B Buffer data
          while (Serial.available() > 0) {
            dummy = Serial.read();
          // This will block until 2 * ms bytes arrive OR 10ms pass without data
          // Cast the int16_t array pointer to a byte pointer for readBytes
            int bytesRead = Serial.readBytes((byte*)awgoutb, ms*2);
          // address DACB 2X REF MCP4822
          }
          break;
        case 't': // change the analog Scope Sample Rate value S/Sec
          st2 = Serial.parseInt();
          if(st2>0){
            st=st2;
            if(st>=2000){
              dt = st;
            } else{
              dt = 2000;
            }
          }
          break;
        //
        case 'b': // change number of samples to capture
          bs = Serial.parseInt();
          if(bs>bmax){
            bs=bmax;
          }
          tbs = bs * 2;
          rbs = bs * 3;
          fbs = bs * 4;
          vbs = bs * 5;
          sbs = bs * 6;
          ebs = bs * 7;
          gbs = bs * 8;
          break;
        case 'F': // 
          c2 = Serial.read();
          if(c2=='H'){
            pinMode(9, OUTPUT);
            digitalWrite(9, HIGH);
          } else if(c2=='O'){
            pinMode(9, INPUT);
          } else if(c2=='L'){
            pinMode(9, OUTPUT);
            digitalWrite(9, LOW);
          } else if(c2=='T'){
            pwmf= Serial.parseInt();
            pinMode(9, OUTPUT);
            tone(9, pwmf);
          }
          break;
        case 'f': // 
          c2 = Serial.read();
          if(c2=='H'){
            pinMode(8, OUTPUT);
            digitalWrite(8, HIGH);
          } else if(c2=='O'){
            pinMode(8, INPUT);
          } else if(c2=='L'){
            pinMode(8, OUTPUT);
            digitalWrite(8, LOW);
          } else if(c2=='T'){
            pwmf= Serial.parseInt();
            pinMode(8, OUTPUT);
            tone(8, pwmf);
          }
          break;
        case 'H': // 
          c2 = Serial.read();
          if(c2=='H'){
            pinMode(11, OUTPUT);
            digitalWrite(11, HIGH);
          } else if(c2=='O'){
            pinMode(11, INPUT);
          } else if(c2=='L'){
            pinMode(11, OUTPUT);
            digitalWrite(11, LOW);
          } else if(c2=='T'){
            pwmf= Serial.parseInt();
            pinMode(11, OUTPUT);
            tone(11, pwmf);
          }
          break;
        case 'h': // 
          c2 = Serial.read();
          if(c2=='H'){
            pinMode(10, OUTPUT);
            digitalWrite(10, HIGH);
          } else if(c2=='O'){
            pinMode(10, INPUT);
          } else if(c2=='L'){
            pinMode(10, OUTPUT);
            digitalWrite(10, LOW);
          } else if(c2=='T'){
            pwmf= Serial.parseInt();
            pinMode(10, OUTPUT);
            tone(10, pwmf);
          }
          break;
        case 'G': // enable - disable AWG A output
          c2 = Serial.read();
          if(c2=='o'){
            awgona = 1;
          }else if(c2=='R'){
            randalow = Serial.parseInt();
            if(randalow > 4095){
                randalow=4095;
            }
            if(randalow < 0){
              randalow=0;
            }
            c2 = Serial.read();
            if(c2=='U'){
              randahi = Serial.parseInt();
              if(randahi > 4095){
                randahi=4095;
              }
              if(randahi < 0){
                randahi=0;
              }
            }
            awgona = 2;
          }else if(c2=='D'){
            awgona = 3;
          }else if(c2=='r'){
            awgona = 4;
          }else{
            awgona = 0;
          }
          break;
        case 'g': // enable - disable AWG B output
          c2 = Serial.read();
          if(c2=='o'){
            awgonb = 1;
          } else if(c2=='R'){
            randblow = Serial.parseInt();
            if(randblow > 4095){
                randblow=4095;
            }
            if(randblow < 0){
              randblow=0;
            }
            c2 = Serial.read();
            if(c2=='U'){
              randbhi = Serial.parseInt();
              if(randbhi > 4095){
                randbhi=4095;
              }
              if(randbhi < 0){
                randbhi=0;
              }
            }
            awgonb = 2;
          }else if(c2=='D'){
            awgonb = 3;
          }else if(c2=='r'){
            awgonb = 4;
          }else{
            awgonb = 0;
          }
          break;
	      case 'z': // send serial data to AWG A/B output or PMOD
          c2 = Serial.read();
          if(c2=='a'){
            awgona = 0;
            awgval = Serial.parseInt();
            awgval = awgval | 0b0001000000000000; // address DACA 2X REF MCP4822
            SPI.transfer16(awgval); 
          } else if(c2=='b'){
            awgonb = 0;
            awgval = Serial.parseInt();
            awgval = awgval | 0b1001000000000000; // address DACB 2X REF MCP4822
            SPI.transfer16(awgval);
          } else if(c2=='p'){
            awgval = Serial.parseInt();
            SPI1.transfer16(awgval); // send 16 bit value to PMOD SPI
          }
          break;
        case 'S': // set up PMOD SPI port
          SPI1.setRX(12);  // (RP2040 ZERO pin 8, 12)
          SPI1.setCS(13);  // (RP2040 ZERO pin 9, 13)
          SPI1.setSCK(14); // (RP2040 ZERO pin 10, 14)
          SPI1.setTX(15);  // (RP2040 ZERO pin 11, 15)
          SPI1.begin(true);
          smode = Serial.parseInt();
          if(smode==0){
            SPI1.beginTransaction(SPISettings(5000000, MSBFIRST, SPI_MODE0));
          } else if(smode==1){
            SPI1.beginTransaction(SPISettings(5000000, MSBFIRST, SPI_MODE1));
          } else if(smode==2){
            SPI1.beginTransaction(SPISettings(5000000, MSBFIRST, SPI_MODE2));
          } else if(smode==3){
            SPI1.beginTransaction(SPISettings(5000000, MSBFIRST, SPI_MODE3));  
          }
          break;
        case 'R': // Reset AWG start point at start of aquire
          sync = Serial.parseInt();
          break;
        case 'r': // Set AWG start address when case R > 0
          point = Serial.parseInt();
          break;
          //
        case 'E': // configure 8 upper I/O pins as inputs for digi capture
          pinMode(8, INPUT); // Aux common Clock input 
          pinMode(9, INPUT); // Aux common Data input
          pinMode(10, INPUT); // Aux common Reset input
          pinMode(11, INPUT); // AUX CSD strobe for switch chip D 
          pinMode(12, INPUT); // Aux CSC strobe for switch chip E
          pinMode(13, INPUT); // Aux CSE strobe for switch chip C
          pinMode(14, INPUT); // AUX CSB strobe for switch chip B 
          pinMode(15, INPUT); // Aux CSA strobe for switch chip A
          break;
          //
        case 'e': // configure 8 upper I/O pins as outputs to drive Aux matrix
          pinMode(8, OUTPUT); // Aux common Clock input 
          pinMode(9, OUTPUT); // Aux common Data input
          pinMode(10, OUTPUT); // Aux common Reset input
          pinMode(11, OUTPUT); // AUX CSD strobe for switch chip D 
          pinMode(12, OUTPUT); // Aux CSC strobe for switch chip E
          pinMode(13, OUTPUT); // Aux CSE strobe for switch chip C
          pinMode(14, OUTPUT); // AUX CSB strobe for switch chip B 
          pinMode(15, OUTPUT); // Aux CSA strobe for switch chip A
          // Set I/O output idle states
          digitalWrite(8, HIGH); // Aux CLK input idles High
          delayMicroseconds(6); // Wait
          digitalWrite(10, HIGH); // Toggel Aux Reset pin High
          delayMicroseconds(6); // Wait
          digitalWrite(10, LOW); // Aux Reset input defaults Low
          digitalWrite(9, LOW); // Aux Data input defaults Low
          digitalWrite(15, LOW); // Aux Chip A Strobe input defaults Low
          digitalWrite(14, LOW); // Aux Chip B Strobe input defaults Low
          digitalWrite(13, LOW); // Aux Chip E Strobe input defaults Low
          digitalWrite(11, LOW); // Aux Chip D Strobe input defaults Low
          digitalWrite(12, LOW); // Aux Chip C Strobe input defaults Low
          break;
          //
        case 'K': // Set upper 8 GPIO bits output value
          awgval =  Serial.parseInt(); // an 8 bit number 0 - 255
          awgval = (awgval << 8);
          gpio_put_masked(0x0FF00, awgval);
          break;
          //
        case '?': // Config Comp ID switch
          c2 = Serial.parseInt(); // Inhibit value
          if(c2 == 0){
            digitalWrite(16, LOW); // InHib Low
          }else{
            digitalWrite(16, HIGH); // InHib High
          }
          c2 = Serial.parseInt(); // Switch A value
          if(c2 == 0){
            digitalWrite(22, LOW); // Sw A Low
          }else{
            digitalWrite(22, HIGH); // Sw A High
          }
          c2 = Serial.parseInt(); // Switch B value
          if(c2 == 0){
            digitalWrite(21, LOW); // Sw B Low
          }else{
            digitalWrite(21, HIGH); // Sw B High
          }
          c2 = Serial.parseInt(); // Switch C value
          if(c2 == 0){
            digitalWrite(20, LOW); // Sw C Low
          }else{
            digitalWrite(20, HIGH); // Sw C High
          }
          break;
        //
        case 'A': // set input pin value for scope channel Ain1
          Ain1 = Serial.parseInt() + 26;
          break;
        case 'B': // set input pin value for scope channel Ain2
          Ain2 = Serial.parseInt() + 26;
          break;
        case 'C': // set input pin value for scope channel Ain3
          Ain3 = Serial.parseInt() + 26;
          break;
        case 'D': // set input pin value for scope channel Ain4
          Ain4 = Serial.parseInt() + 26;
          break;
        case '1': // do scope ch a single capture
        // if sync is on reset start of awg buffer pointer
          adc.setPins(Ain1);     // Switch to capturing on Ain1
          if (sync > 0 ) {
            if (awgona == 1 || awgonb == 1){
              awgtpa = awgona;
              awgtpb = awgonb;
              awgona = 0;
              awgonb = 0;
              while ( n != point || m != point ) {
                n = point;
                m = point;
              }
              delayMicroseconds(6);
              awgona = awgtpa;
              awgonb = awgtpb;
              delayMicroseconds(sync);
            }
          }
          adc.begin(st); // Start ADC DMA at st sample rate
          SamplesCollected = 0;
          while(SamplesCollected < bs) {
            if (adc.available() >= 1) {
              measa = adc.read();
              scopea[SamplesCollected] = (measa & 0xFF00) >> 8;
              scopea[SamplesCollected+bs] = measa & 0xFF;
              SamplesCollected++;
            }else{
              delayMicroseconds(1);
            }
          }
          digitalWrite(led, HIGH); // Toggel LED High while sending data
          Serial.print("stReal= ");
          Serial.println(st); // report set sample rate
          // dump buffer over serial
          Serial.write(scopea, tbs);
          Serial.println("");
          //
          digitalWrite(led, LOW);
          adc.end();               // Must stop ADC DMA
          adc.setBuffers(4, 48);
          break;
          //
        case '2': // do scope ch a and b single capture
        // if sync is on reset start of awg buffer pointer
          adc.setPins(Ain1, Ain2);     // Switch to capturing on Ain1 and Ain2
          if (sync > 0 ) {
            if (awgona == 1 || awgonb == 1){
              awgtpa = awgona;
              awgtpb = awgonb;
              awgona = 0;
              awgonb = 0;
              while ( n != point || m != point ) {
                n = point;
                m = point;
              }
              delayMicroseconds(6);
              awgona = awgtpa;
              awgonb = awgtpb;
              delayMicroseconds(sync);
            }
          }
          adc.begin(st); // Start ADC DMA at 1/2 st sample rate for 2 channels
          SamplesCollected = 0;
          while(SamplesCollected < bs) {
            if (adc.available() >= 2) {
              measa = adc.read();
              measb = adc.read();
              scopea[SamplesCollected] = (measa & 0xFF00) >> 8;
              scopea[SamplesCollected+bs] = measa & 0xFF;
              scopea[SamplesCollected+tbs] = (measb & 0xFF00) >> 8;
              scopea[SamplesCollected+rbs] = measb & 0xFF;
              SamplesCollected++;
            }else{
              delayMicroseconds(1);
            }
          }
          digitalWrite(led, HIGH); // Toggel LED High while sending data
          Serial.print("stReal= ");
          Serial.println(st);
          // Dump Buffer over serial
          Serial.write(scopea, fbs);
          Serial.println("");
          //
          digitalWrite(led, LOW);  // turn the LED off (HIGH is the voltage level)
          adc.end();               // Must stop ADC DMA
          adc.setBuffers(4, 48);
          break;
          //
        case '3': // do scope ch a b and c single capture
        // if sync is on reset start of awg buffer pointer
          adc.setPins(Ain1, Ain2, Ain3);     // Switch to capturing on Ain1, Ain2 and Ain3
          if (sync > 0 ) {
            if (awgona == 1 || awgonb == 1){
              awgtpa = awgona;
              awgtpb = awgonb;
              awgona = 0;
              awgonb = 0;
              while ( n != point || m != point ) {
                n = point;
                m = point;
              }
              delayMicroseconds(6);
              awgona = awgtpa;
              awgonb = awgtpb;
              delayMicroseconds(sync);
            }
          }
          adc.begin(st); // Start ADC DMA at 1/3 st sample rate for 3 channels
          SamplesCollected = 0;
          while(SamplesCollected < bs) {
            if (adc.available() >= 3) {
              measa = adc.read();
              measb = adc.read();
              measc = adc.read();
              scopea[SamplesCollected] = (measa & 0xFF00) >> 8;
              scopea[SamplesCollected+bs] = measa & 0xFF;
              scopea[SamplesCollected+tbs] = (measb & 0xFF00) >> 8;
              scopea[SamplesCollected+rbs] = measb & 0xFF;
              scopea[SamplesCollected+fbs] = (measc & 0xFF00) >> 8;
              scopea[SamplesCollected+vbs] = measc & 0xFF;
              SamplesCollected++;
              //Serial.print("SamplesCollected= ");
              //Serial.println(SamplesCollected);
            }else{
              delayMicroseconds(1);
              //Serial.print("Sample = ");
              //Serial.println(adc.read());
            }
          }
          digitalWrite(led, HIGH); // Toggel LED High while sending data
          Serial.print("stReal= ");
          Serial.println(st);
          // Dump Buffer over serial
          Serial.write(scopea, sbs);
          Serial.println("");
          //
          digitalWrite(led, LOW);  // turn the LED off (HIGH is the voltage level)
          adc.end();               // Must stop ADC DMA
          adc.setBuffers(4, 48);
          break;
          //
        case '5': // 1 analog and digital channels read
        // if sync is on reset start of awg buffer pointer
          adc.setPins(Ain1);     // Switch to capturing on Ain1
          if (sync > 0 ) {
            if (awgona == 1 || awgonb == 1){
              awgtpa = awgona;
              awgtpb = awgonb;
              awgona = 0;
              awgonb = 0;
              while ( n != point || m != point ) {
                n = point;
                m = point;
              }
              delayMicroseconds(6);
              awgona = awgtpa;
              awgonb = awgtpb;
              delayMicroseconds(sync);
            }
          }
          SamplesCollected = 0;
          // 2. Clear out any residual, stale data from the PIO FIFO or hardware registers
          pio_sm_set_enabled(pio, sm, false); // Make sure it's off
          // Set digital dma sample rate to st
          clk_divider = (float)clock_get_hz(clk_sys) / (float)dt;
          pio_sm_set_clkdiv(pio, sm, clk_divider );
          //
          pio_sm_clear_fifos(pio, sm);        // Flush old residual bits
          pio_sm_restart(pio, sm);            // Reset the clock dividers / internal state
          pio_sm_clkdiv_restart(pio, sm);
          pio_sm_exec(pio, sm, pio_encode_jmp(offset)); // Force execution back to step 0
          // 3. Re-configure the DMA channel with a fresh setup
          dma_channel_configure(
            dma_chan,
            &dma_conf,
            scoped,       // Destination RAM pointer (resets back to element 0)
            &pio->rxf[sm],        // Source register
            bs,        // Total count of transfers resets to full length
            true                  // True = Arm and turn on the DMA channel immediately
          );
          // 4. Run the sequence
          //dma_channel_start(dma_chan);       // Arm the DMA engine
          pio_sm_set_enabled(pio, sm, true); // Fire up the PIO sampling engine
          adc.begin(st); // Start ADC DMA at st sample rate
          //
          while(SamplesCollected < bs) {
            if (adc.available() >= 1) {
              measa = adc.read();
              scopea[SamplesCollected] = (measa & 0xFF00) >> 8;
              scopea[SamplesCollected+bs] = measa & 0xFF;
              SamplesCollected++;
            }else{
              delayMicroseconds(1);
            }
          }
          // Pause CPU execution until the DMA hardware finishes filling the buffer
          dma_channel_wait_for_finish_blocking(dma_chan);
          // Safe teardown
          pio_sm_set_enabled(pio, sm, false); // Stop digital DMA
          adc.end();               // Stop ADC DMA
          adc.setBuffers(4, 48);
          //
          digitalWrite(led, HIGH); // Toggel LED High while sending data
          Serial.print("stReal= ");
          Serial.println(st); // report set sample rate
          // dump buffer over serial
          Serial.write(scopea, tbs);
          Serial.write(scoped, bs);
          Serial.println("");
          //
          digitalWrite(led, LOW);
          break;
        //
        case '6': // 2 analog and digital channels read
        // if sync is on reset start of awg buffer pointer
          adc.setPins(Ain1, Ain2);     // Switch to capturing on Ain1 and Ain2
          if (sync > 0 ) {
            if (awgona == 1 || awgonb == 1){
              awgtpa = awgona;
              awgtpb = awgonb;
              awgona = 0;
              awgonb = 0;
              while ( n != point || m != point ) {
                n = point;
                m = point;
              }
              delayMicroseconds(6);
              awgona = awgtpa;
              awgonb = awgtpb;
              delayMicroseconds(sync);
            }
          }
          SamplesCollected = 0;
          // 2. Clear out any residual, stale data from the PIO FIFO or hardware registers
          pio_sm_set_enabled(pio, sm, false); // Make sure it's off
          // Set digital dma sample rate to st
          clk_divider = (float)clock_get_hz(clk_sys) / (float)dt;
          pio_sm_set_clkdiv(pio, sm, clk_divider );
          //
          pio_sm_clear_fifos(pio, sm);        // Flush old residual bits
          pio_sm_restart(pio, sm);            // Reset the clock dividers / internal state
          pio_sm_clkdiv_restart(pio, sm);
          pio_sm_exec(pio, sm, pio_encode_jmp(offset)); // Force execution back to step 0
          // 3. Re-configure the DMA channel with a fresh setup
          dma_channel_configure(
            dma_chan,
            &dma_conf,
            scoped,       // Destination RAM pointer (resets back to element 0)
            &pio->rxf[sm],        // Source register
            bs,        // Total count of transfers resets to full length
            true                  // True = Arm and turn on the DMA channel immediately
          );
          // 4. Run the sequence
          //dma_channel_start(dma_chan);       // Arm the DMA engine
          pio_sm_set_enabled(pio, sm, true); // Fire up the PIO sampling engine
          adc.begin(st); // Start ADC DMA at st sample rate
          //
          while(SamplesCollected < bs) {
            if (adc.available() >= 2) {
              measa = adc.read();
              measb = adc.read();
              scopea[SamplesCollected] = (measa & 0xFF00) >> 8;
              scopea[SamplesCollected+bs] = measa & 0xFF;
              scopea[SamplesCollected+tbs] = (measb & 0xFF00) >> 8;
              scopea[SamplesCollected+rbs] = measb & 0xFF;
              SamplesCollected++;
            }else{
              delayMicroseconds(1);
            }
          }
          // Pause CPU execution until the DMA hardware finishes filling the buffer
          dma_channel_wait_for_finish_blocking(dma_chan);
          // Safe teardown
          pio_sm_set_enabled(pio, sm, false); // Stop digital DMA
          adc.end();               // Stop ADC DMA
          adc.setBuffers(4, 48);
          //
          digitalWrite(led, HIGH); // Toggel LED High while sending data
          Serial.print("stReal= ");
          Serial.println(st); // report set sample rate
          // dump buffer over serial
          Serial.write(scopea, fbs);
          Serial.write(scoped, bs);
          Serial.println("");
          //
          digitalWrite(led, LOW);
          break;
        //
        case '7': // 3 analog and digital channels read
        // if sync is on reset start of awg buffer pointer
          adc.setPins(Ain1, Ain2, Ain3);     // Switch to capturing on Ain1 Ain2 and Ain3
          if (sync > 0 ) {
            if (awgona == 1 || awgonb == 1){
              awgtpa = awgona;
              awgtpb = awgonb;
              awgona = 0;
              awgonb = 0;
              while ( n != point || m != point ) {
                n = point;
                m = point;
              }
              delayMicroseconds(6);
              awgona = awgtpa;
              awgonb = awgtpb;
              delayMicroseconds(sync);
            }
          }
          SamplesCollected = 0;
          // 2. Clear out any residual, stale data from the PIO FIFO or hardware registers
          pio_sm_set_enabled(pio, sm, false); // Make sure it's off
          // Set digital dma sample rate to st
          clk_divider = (float)clock_get_hz(clk_sys) / (float)dt;
          pio_sm_set_clkdiv(pio, sm, clk_divider );
          //
          pio_sm_clear_fifos(pio, sm);        // Flush old residual bits
          pio_sm_restart(pio, sm);            // Reset the clock dividers / internal state
          pio_sm_clkdiv_restart(pio, sm);
          pio_sm_exec(pio, sm, pio_encode_jmp(offset)); // Force execution back to step 0
          // 3. Re-configure the DMA channel with a fresh setup
          dma_channel_configure(
            dma_chan,
            &dma_conf,
            scoped,       // Destination RAM pointer (resets back to element 0)
            &pio->rxf[sm],        // Source register
            bs,        // Total count of transfers resets to full length
            true                  // True = Arm and turn on the DMA channel immediately
          );
          // 4. Run the sequence
          //dma_channel_start(dma_chan);       // Arm the DMA engine
          pio_sm_set_enabled(pio, sm, true); // Fire up the PIO sampling engine
          adc.begin(st); // Start ADC DMA at st sample rate
          //
          while(SamplesCollected < bs) {
            if (adc.available() >= 3) {
              measa = adc.read();
              measb = adc.read();
              measc = adc.read();
              scopea[SamplesCollected] = (measa & 0xFF00) >> 8;
              scopea[SamplesCollected+bs] = measa & 0xFF;
              scopea[SamplesCollected+tbs] = (measb & 0xFF00) >> 8;
              scopea[SamplesCollected+rbs] = measb & 0xFF;
              scopea[SamplesCollected+fbs] = (measc & 0xFF00) >> 8;
              scopea[SamplesCollected+vbs] = measc & 0xFF;
              SamplesCollected++;
            }else{
              delayMicroseconds(1);
            }
          }
          // Pause CPU execution until the DMA hardware finishes filling the buffer
          dma_channel_wait_for_finish_blocking(dma_chan);
          // Safe teardown
          pio_sm_set_enabled(pio, sm, false); // Stop digital DMA
          adc.end();               // Stop ADC DMA
          adc.setBuffers(4, 48);
          //
          digitalWrite(led, HIGH); // Toggel LED High while sending data
          Serial.print("stReal= ");
          Serial.println(st); // report set sample rate
          // dump buffer over serial
          Serial.write(scopea, sbs);
          Serial.write(scoped, bs);
          Serial.println("");
          //
          digitalWrite(led, LOW);
          break;
        //
        case '8': // Just digital channels read
          if (sync > 0 ) {
            if (awgona == 1 || awgonb == 1){
              awgtpa = awgona;
              awgtpb = awgonb;
              awgona = 0;
              awgonb = 0;
              while ( n != point || m != point ) {
                n = point;
                m = point;
              }
              delayMicroseconds(5);
              awgona = awgtpa;
              awgonb = awgtpb;
              delayMicroseconds(sync);
            }
          }
          // 2. Clear out any residual, stale data from the PIO FIFO or hardware registers
          pio_sm_set_enabled(pio, sm, false); // Make sure it's off
          // Set digital dma sample rate to st
          clk_divider = (float)clock_get_hz(clk_sys) / (float)dt;
          pio_sm_set_clkdiv(pio, sm, clk_divider );
          //
          pio_sm_clear_fifos(pio, sm);        // Flush old residual bits
          pio_sm_restart(pio, sm);            // Reset the clock dividers / internal state
          pio_sm_clkdiv_restart(pio, sm);
          pio_sm_exec(pio, sm, pio_encode_jmp(offset)); // Force execution back to step 0
          // 3. Re-configure the DMA channel with a fresh setup
          dma_channel_configure(
            dma_chan,
            &dma_conf,
            scoped,       // Destination RAM pointer (resets back to element 0)
            &pio->rxf[sm],        // Source register
            bs,        // Total count of transfers resets to full length
            true                  // True = Arm and turn on the DMA channel immediately
          );
          // 4. Run the sequence
          //dma_channel_start(dma_chan);       // Arm the DMA engine
          pio_sm_set_enabled(pio, sm, true); // Fire up the PIO sampling engine
          // Pause CPU execution until the DMA hardware finishes filling the buffer
          dma_channel_wait_for_finish_blocking(dma_chan);
          // Safe teardown
          pio_sm_set_enabled(pio, sm, false);
          // 5. Output results
          //stReal=TotalReal/bs; // calculate the average time for each reading
          digitalWrite(led, HIGH); // Toggel LED High while sending data
          Serial.print("stReal= ");
          Serial.println(st); // report sample rate
          // dump buffer over serial
          Serial.write(scoped, bs);
          Serial.println("");
          //
          digitalWrite(led, LOW);
          break;
          //
        case 'x': // Reset all cross point switches to off
          digitalWrite(2, HIGH); // Toggel Reset pin High
          delayMicroseconds(6); // Wait
          digitalWrite(2, LOW); // Toggel Reset pin Low
          break;
          //
        case 'X': // set cross point switch at address x , y, on chip () to on / off
          xadr = Serial.parseInt();
          if(xadr>7){
            xadr=7;
          }
          yadr = Serial.parseInt();
          if(yadr>15){
            yadr=15;
          }
          cadr = Serial.parseInt();
          if(cadr>5){
            cadr=5;
          }
          if(cadr==1){
            dadr=7;
          }
          if(cadr==2){
            dadr=6;
          }
          if(cadr==3){
            dadr=5;
          }
          if(cadr==4){
            dadr=3;
          }
          if(cadr==5){
            dadr=4;
          }
          swon = Serial.parseInt();
          digitalWrite(led, HIGH); // Toggel LED High while sending data
          // Send x y address to chip(s)
          digitalWrite(0, HIGH); // CLK input idles High
          // Send first data bit
          if(xadr & 0b100) {
            digitalWrite(1, HIGH); // Data is High
          }else{
            digitalWrite(1, LOW); // Data is Low
          }
          delayMicroseconds(1); // Wait
          digitalWrite(0, LOW); // CLK Low
          delayMicroseconds(5); // Wait
          digitalWrite(0, HIGH); // CLK High
          delayMicroseconds(1); // Wait
          // Send Second data bit
          if(xadr & 0b010) {
            digitalWrite(1, HIGH); // Data is High
          }else{
            digitalWrite(1, LOW); // Data is Low
          }
          delayMicroseconds(4); // Wait
          digitalWrite(0, LOW); // CLK Low
          delayMicroseconds(5); // Wait
          digitalWrite(0, HIGH); // CLK High
          delayMicroseconds(1); // Wait
          // Send third data bit
          if(xadr & 0b001) {
            digitalWrite(1, HIGH); // Data is High
          }else{
            digitalWrite(1, LOW); // Data is Low
          }
          delayMicroseconds(4); // Wait
          digitalWrite(0, LOW); // CLK Low
          delayMicroseconds(5); // Wait
          digitalWrite(0, HIGH); // CLK High
          delayMicroseconds(1); // Wait
          // Now Yaddr
          // Send first data bit
          if(yadr & 0b1000) {
            digitalWrite(1, HIGH); // Data is High
          }else{
            digitalWrite(1, LOW); // Data is Low
          }
          delayMicroseconds(4); // Wait
          digitalWrite(0, LOW); // CLK Low
          delayMicroseconds(5); // Wait
          digitalWrite(0, HIGH); // CLK High
          delayMicroseconds(1); // Wait
          // Send Second data bit
          if(yadr & 0b0100) {
            digitalWrite(1, HIGH); // Data is High
          }else{
            digitalWrite(1, LOW); // Data is Low
          }
          delayMicroseconds(4); // Wait
          digitalWrite(0, LOW); // CLK Low
          delayMicroseconds(5); // Wait
          digitalWrite(0, HIGH); // CLK High
          delayMicroseconds(1); // Wait
          // Send Third data bit
          if(yadr & 0b0010) {
            digitalWrite(1, HIGH); // Data is High
          }else{
            digitalWrite(1, LOW); // Data is Low
          }
          delayMicroseconds(4); // Wait
          digitalWrite(0, LOW); // CLK Low
          delayMicroseconds(5); // Wait
          digitalWrite(0, HIGH); // CLK High
          delayMicroseconds(1); // Wait
          // Send fourth data bit
          if(yadr & 0b0001) {
            digitalWrite(1, HIGH); // Data is High
          }else{
            digitalWrite(1, LOW); // Data is Low
          }
          delayMicroseconds(4); // Wait
          digitalWrite(0, LOW); // CLK Low
          delayMicroseconds(5); // Wait
          digitalWrite(0, HIGH); // CLK High
          delayMicroseconds(1); // Wait
          // Now Strobe which chip
          if(swon == 1){
            digitalWrite(1, HIGH); // Data is High switch on
          }else{
            digitalWrite(1, LOW); // Data is Low switch off
          }
          //
          delayMicroseconds(4); // Wait
          digitalWrite(dadr, HIGH); // STB High
          delayMicroseconds(5); // Wait
          digitalWrite(dadr, LOW); // STB Low
          delayMicroseconds(5); // Wait
          digitalWrite(1, LOW); // Data is Low switch off
          digitalWrite(led, LOW); // Toggel LED Low after sending data
          break;
          //
        case 'y': // Reset all cross point switches on Aux board to off
          digitalWrite(10, HIGH); // Toggel Reset pin High
          delayMicroseconds(6); // Wait
          digitalWrite(10, LOW); // Toggel Reset pin Low
          break;
          //
        case 'Y': // Aux set cross point switch at address x , y, on chip () to on / off
          xadr = Serial.parseInt();
          if(xadr>7){
            xadr=7;
          }
          yadr = Serial.parseInt();
          if(yadr>15){
            yadr=15;
          }
          cadr = Serial.parseInt();
          if(cadr>5){
            cadr=5;
          }
          if(cadr==1){
            dadr=15; // CSA
          }
          if(cadr==2){
            dadr=14; // CSB
          }
          if(cadr==3){
            dadr=12; // CSC
          }
          if(cadr==4){
            dadr=11; // CSD
          }
          if(cadr==5){
            dadr=13; // CSE
          }
          swon = Serial.parseInt();
          digitalWrite(led, HIGH); // Toggel LED High while sending data
          // Send x y address to chip(s)
          digitalWrite(8, HIGH); // Aux CLK input idles High
          // Send first data bit
          if(xadr & 0b100) {
            digitalWrite(9, HIGH); // Aux Data is High
          }else{
            digitalWrite(9, LOW); // Aux Data is Low
          }
          delayMicroseconds(1); // Wait
          digitalWrite(8, LOW); // CLK Low
          delayMicroseconds(5); // Wait
          digitalWrite(8, HIGH); // CLK High
          delayMicroseconds(1); // Wait
          // Send Second data bit
          if(xadr & 0b010) {
            digitalWrite(9, HIGH); // Data is High
          }else{
            digitalWrite(9, LOW); // Data is Low
          }
          delayMicroseconds(4); // Wait
          digitalWrite(8, LOW); // CLK Low
          delayMicroseconds(5); // Wait
          digitalWrite(8, HIGH); // CLK High
          delayMicroseconds(1); // Wait
          // Send third data bit
          if(xadr & 0b001) {
            digitalWrite(9, HIGH); // Data is High
          }else{
            digitalWrite(9, LOW); // Data is Low
          }
          delayMicroseconds(4); // Wait
          digitalWrite(8, LOW); // CLK Low
          delayMicroseconds(5); // Wait
          digitalWrite(8, HIGH); // CLK High
          delayMicroseconds(1); // Wait
          // Now Yaddr
          // Send first data bit
          if(yadr & 0b1000) {
            digitalWrite(9, HIGH); // Data is High
          }else{
            digitalWrite(9, LOW); // Data is Low
          }
          delayMicroseconds(4); // Wait
          digitalWrite(8, LOW); // CLK Low
          delayMicroseconds(5); // Wait
          digitalWrite(8, HIGH); // CLK High
          delayMicroseconds(1); // Wait
          // Send Second data bit
          if(yadr & 0b0100) {
            digitalWrite(9, HIGH); // Data is High
          }else{
            digitalWrite(9, LOW); // Data is Low
          }
          delayMicroseconds(4); // Wait
          digitalWrite(8, LOW); // CLK Low
          delayMicroseconds(5); // Wait
          digitalWrite(8, HIGH); // CLK High
          delayMicroseconds(1); // Wait
          // Send Third data bit
          if(yadr & 0b0010) {
            digitalWrite(9, HIGH); // Data is High
          }else{
            digitalWrite(9, LOW); // Data is Low
          }
          delayMicroseconds(4); // Wait
          digitalWrite(8, LOW); // CLK Low
          delayMicroseconds(5); // Wait
          digitalWrite(8, HIGH); // CLK High
          delayMicroseconds(1); // Wait
          // Send fourth data bit
          if(yadr & 0b0001) {
            digitalWrite(9, HIGH); // Data is High
          }else{
            digitalWrite(9, LOW); // Data is Low
          }
          delayMicroseconds(4); // Wait
          digitalWrite(8, LOW); // CLK Low
          delayMicroseconds(5); // Wait
          digitalWrite(8, HIGH); // CLK High
          delayMicroseconds(1); // Wait
          // Now Strobe which chip
          if(swon == 1){
            digitalWrite(9, HIGH); // Data is High switch on
          }else{
            digitalWrite(9, LOW); // Data is Low switch off
          }
          //
          delayMicroseconds(4); // Wait
          digitalWrite(dadr, HIGH); // Aux STB High
          delayMicroseconds(5); // Wait
          digitalWrite(dadr, LOW); // Aux STB Low
          delayMicroseconds(5); // Wait
          digitalWrite(9, LOW); // Data is Low switch off
          digitalWrite(led, LOW); // Toggel LED Low after sending data
          break;
          //
      }
    }
  }
}

