/* SPDX-License-Identifier: GPL-3.0-or-later */
/* Unpowered contact scan: one ZIF pin driven low, rest weak pull-up inputs. */
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include "minipro.h"
int main(void){
  uint8_t dir[64],st[64],z[64];int rc=1;
  minipro_handle_t*h=minipro_open(0);if(!h)return 1;
  if(h->version!=MP_T48||minipro_reset_state(h))goto out;
  for(int p=-1;p<40;p++){
    memset(dir,MP_PIN_DIRECTION_IN|MP_PIN_PULLUP,sizeof dir);memset(st,0,sizeof st);
    if(p>=0)dir[p]=MP_PIN_DIRECTION_OUT;
    if(minipro_set_zif_direction(h,dir)||minipro_set_zif_state(h,st))goto out;
    usleep(5000);
    if(minipro_get_zif_state(h,z))goto out;
    printf("low=%2d also low:",p+1);
    for(int i=0;i<40;i++)if(!z[i]&&i!=p)printf(" %d",i+1);
    if(p>=0&&z[p])printf("  (driven pin reads HIGH)");
    puts("");
  }
  rc=0;
out:minipro_reset_state(h);minipro_close(h);return rc;}
