import sys
def parse(s):
    i=0; n=len(s)
    def skip():
        nonlocal i
        while i<n and s[i] in ' \r\n\t,﻿': i+=1
    def val():
        nonlocal i
        skip()
        c=s[i]
        if c=='{':
            i+=1; out=[]
            while True:
                skip()
                if s[i]=='}': i+=1; return out
                out.append(val())
        if c=='"':
            i+=1; buf=[]
            while True:
                j=s.index('"',i)
                buf.append(s[i:j]); i=j+1
                if i<n and s[i]=='"': buf.append('"'); i+=1; continue
                return ''.join(buf)
        j=i
        while i<n and s[i] not in ',}\r\n': i+=1
        return s[j:i].strip()
    return val()
def find(t, pred, path=()):
    if pred(t): yield path
    if isinstance(t,list):
        for k,x in enumerate(t): yield from find(x,pred,path+(k,))
def at(t,path):
    for k in path: t=t[k]
    return t
