#!/bin/bash
# jalankan di folder src setelah frames dan audio_chN.wav ada
set -e; mkdir -p out
VF="scale=1080:1920:out_color_matrix=bt709:out_range=tv,format=yuv420p"; COL="-pix_fmt yuv420p -colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv"
for c in ch1 ch2 ch3; do
  ffmpeg -y -hide_banner -loglevel error -framerate 30 -i frames/$c/%04d.png -i audio_$c.wav -vf "$VF" -c:v libx264 -preset slow -crf 17 $COL -r 30 -c:a aac -b:a 192k -ar 44100 -shortest -movflags +faststart out/ARMOR_$c.mp4
done
ffmpeg -y -hide_banner -loglevel error -framerate 30 -i frames/ch1/%04d.png -framerate 30 -i frames/ch2/%04d.png -framerate 30 -i frames/ch3/%04d.png -i audio_ch1.wav -i audio_ch2.wav -i audio_ch3.wav -filter_complex "[0:v][1:v]xfade=transition=fade:duration=0.3:offset=15.7[v01];[v01][2:v]xfade=transition=fade:duration=0.3:offset=31.4[vx];[vx]$VF[v];[3:a][4:a]acrossfade=d=0.3[a01];[a01][5:a]acrossfade=d=0.3[a]" -map "[v]" -map "[a]" -c:v libx264 -preset slow -crf 17 $COL -r 30 -c:a aac -b:a 192k -ar 44100 -movflags +faststart out/ARMOR_Einthoven_PPG_ML_full.mp4
