#!/usr/bin/env python3
"""Repair mtools FAT32 '..' entries, only after validating the directory graph.

Based on fix-dotdot.py of the axrt.org rpi-scripts. This
bounded implementation validates BPB, chains and cycles before its first write.
Use only on an owned, stopped image. It is not a general filesystem repair tool.
"""
import os
import struct
import sys


def repair(path, offset=1048576):
    with open(path,'r+b') as f:
        length=os.fstat(f.fileno()).st_size
        if offset<0 or offset+512>length:raise ValueError('Invalid partition offset')
        f.seek(offset);bpb=f.read(512)
        bps=struct.unpack_from('<H',bpb,11)[0];spc=bpb[13]
        reserved=struct.unpack_from('<H',bpb,14)[0];nf=bpb[16]
        total=struct.unpack_from('<I',bpb,32)[0]
        fat_sectors=struct.unpack_from('<I',bpb,36)[0]
        root=struct.unpack_from('<I',bpb,44)[0]
        if (bpb[510:512]!=b'\x55\xaa' or bps not in (512,1024,2048,4096)
                or spc==0 or spc>128 or spc&(spc-1) or reserved==0 or nf not in (1,2)
                or fat_sectors==0 or struct.unpack_from('<H',bpb,17)[0]!=0
                or struct.unpack_from('<H',bpb,22)[0]!=0):
            raise ValueError('Not a supported FAT32 BPB')
        first=reserved+nf*fat_sectors
        clusters=(total-first)//spc
        if first>=total or offset+total*bps>length or clusters<65525 or (clusters+2)*4>fat_sectors*bps:
            raise ValueError('FAT32 bounds do not fit image')
        f.seek(offset+reserved*bps);fat=f.read(fat_sectors*bps)
        size=bps*spc;claimed=set();pending=[(root,0)];patches=[]
        def chain(start):
            if not 2<=start<clusters+2 or start>=0x0ffffff0:
                raise ValueError('Invalid directory start cluster')
            result=[];c=start
            while c<0x0ffffff8:
                if not 2<=c<clusters+2 or c>=0x0ffffff0 or c in claimed:raise ValueError('Invalid, shared or cyclic directory cluster')
                claimed.add(c);result.append(c)
                c=struct.unpack_from('<I',fat,c*4)[0]&0x0fffffff
            return result
        while pending:
            directory,parent=pending.pop()
            chain_clusters=chain(directory);ended=False
            for cluster in chain_clusters:
                if ended:break
                start=offset+(first+(cluster-2)*spc)*bps
                f.seek(start);data=f.read(size)
                if len(data)!=size:raise ValueError('Short directory read')
                for i in range(0,size,32):
                    entry=data[i:i+32]
                    if entry[0]==0:ended=True;break
                    if entry[0]==0xe5 or entry[11]==0x0f:continue
                    name=entry[:11].rstrip(b' ');attr=entry[11]
                    fc=(struct.unpack_from('<H',entry,20)[0]<<16)|struct.unpack_from('<H',entry,26)[0]
                    if name==b'..':
                        correct=0 if parent==root else parent
                        if directory!=root and fc!=correct:patches.append((start+i,correct))
                    elif attr&0x10 and name!=b'.':pending.append((fc,directory))
        # All bounds and all directory chains were checked before modifying bytes.
        for position,parent in patches:
            f.seek(position+20);f.write(struct.pack('<H',parent>>16))
            f.seek(position+26);f.write(struct.pack('<H',parent&0xffff))
        f.flush();os.fsync(f.fileno())
        return len(patches)


def main():
    try:
        if len(sys.argv) not in (2,3):raise ValueError('Usage: rpi_fix_dotdot.py image [partition_offset]')
        count=repair(sys.argv[1],int(sys.argv[2]) if len(sys.argv)==3 else 1048576)
        print('Repaired',count,'directory parent entries');return 0
    except (OSError,ValueError,struct.error) as exc:
        print(str(exc),file=sys.stderr);return 1


if __name__=='__main__':sys.exit(main())
