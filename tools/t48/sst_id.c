/* SPDX-License-Identifier: GPL-3.0-or-later */
/* SST39SF010A software-ID via T48 pin-level API. Never sends erase/program. */
/* SETOUT is the T48 "set one output pin" command (T48_SET_OUT in minipro). */
#ifndef SETOUT
#define SETOUT 0x36
#endif
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include "minipro.h"
#include "bitbang.h"
#include "usb.h"
#define PKG 32
static uint8_t A[]={12,11,10,9,8,7,6,5,27,26,23,25,4,28,29,3,2,0};
static uint8_t D[]={13,14,15,17,18,19,20,21,0};
static uint8_t CE[]={22,0},OE[]={24,0},WE[]={31,0},G[]={16,0},V[]={32,0};
static uint8_t dir[64],st[64],z[64]; static minipro_handle_t *h;
#define CK(x) do{ if(x){fprintf(stderr,"fail: %s\n",#x);goto out;} }while(0)
/* Drive every output explicitly: libminipro's cache skips pins after a direction change. */
static uint8_t cur[64];
static int put(void){
  static const int first[]={38,30,31}; /* WE, CE, OE (0-based socket pins), driven first */
  for(int k=-3;k<40;k++){int i=k<0?first[k+3]:k;
    if(dir[i]&1||cur[i]==st[i])continue;
    uint8_t m[8]={SETOUT,st[i],0,0,(uint8_t)i};
    if(msg_send(h->usb_handle,m,8))return 1; cur[i]=st[i];}
  return 0;}
static int setdir(void){memset(cur,0xEE,sizeof cur);return minipro_set_zif_direction(h,dir)||put();}
static int dout(int out){
  set_io_pins(dir,D,out?MP_PIN_DIRECTION_OUT:(MP_PIN_DIRECTION_IN|MP_PIN_PULLUP),PKG);
  return setdir();
}
static int wr(uint32_t a,uint8_t d){
  set_bits(st,A,a,PKG); set_bits(st,D,d,PKG); if(put())return 1;
  set_io_pins(st,CE,0,PKG); if(put())return 1;
  set_io_pins(st,WE,0,PKG); if(put())return 1;
  set_io_pins(st,WE,1,PKG); if(put())return 1;
  set_io_pins(st,CE,1,PKG); return put();
}
static int rd(uint32_t a){
  set_bits(st,A,a,PKG); set_io_pins(st,CE,0,PKG); set_io_pins(st,OE,0,PKG);
  if(put())return -1;
  usleep(500);
  if(minipro_get_zif_state(h,z))return -1;
  int v=get_bits(z,D,PKG);
  set_io_pins(st,OE,1,PKG); set_io_pins(st,CE,1,PKG); if(put())return -1;
  return v;
}
int main(void){
  pin_driver_t drv[64]; uint8_t ov=0; int rc=1;
  if(!(h=minipro_open(0)))return 1;
  if(h->version!=MP_T48){minipro_close(h);return 1;}
  CK(minipro_reset_state(h));
  memset(dir,MP_PIN_DIRECTION_IN|MP_PIN_PULLUP,sizeof dir);
  set_io_pins(dir,A,MP_PIN_DIRECTION_OUT,PKG);
  set_io_pins(dir,CE,MP_PIN_DIRECTION_OUT,PKG);set_io_pins(dir,OE,MP_PIN_DIRECTION_OUT,PKG);set_io_pins(dir,WE,MP_PIN_DIRECTION_OUT,PKG);
  set_io_pins(st,CE,1,PKG);set_io_pins(st,OE,1,PKG);set_io_pins(st,WE,1,PKG);
  CK(dout(0));
  memset(drv,0,sizeof drv); set_pwr_pins(drv,G,1,PKG,GND_PIN); set_pwr_pins(drv,V,1,PKG,VCC_PIN);
  CK(minipro_set_pin_drivers(h,drv)); CK(minipro_set_voltages(h,9,0));
  usleep(1500000);
  CK(minipro_get_ovc_status(h,NULL,&ov)); if(ov){puts("OVERCURRENT");goto out;}
  /* active-drive test: pull-downs on; a live blank chip must still read FF when enabled */
  for(int i=0;i<64;i++)dir[i]&=0x7f;
  CK(setdir()); usleep(2000); CK(minipro_get_zif_state(h,z));
  printf("pull-down: disabled=%02X",(unsigned)get_bits(z,D,PKG));
  printf(" enabled=%02X %02X %02X\n",rd(0),rd(1),rd(0x1FFFF));
  for(int i=0;i<64;i++)dir[i]|=(dir[i]&1)?0x80:0;
  dir[0]|=0x81; CK(setdir());
  for(int t=0;t<3;t++){
    int n0=rd(0),n1=rd(1);
    CK(dout(1)); CK(wr(0x5555,0xAA)); CK(wr(0x2AAA,0x55)); CK(wr(0x5555,0x90)); CK(dout(0)); usleep(1000);
    int i0=rd(0),i1=rd(1);
    CK(dout(1)); CK(wr(0x5555,0xAA)); CK(wr(0x2AAA,0x55)); CK(wr(0x5555,0xF0)); CK(dout(0)); usleep(1000);
    printf("array[0,1]=%02X %02X  ID=%02X %02X  after exit=%02X %02X\n",n0,n1,i0,i1,rd(0),rd(1));
  }
  CK(minipro_get_ovc_status(h,NULL,&ov)); printf("overcurrent=%d\n",ov); rc=0;
out: minipro_reset_state(h); minipro_close(h); return rc;
}
