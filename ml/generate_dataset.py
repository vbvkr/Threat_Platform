"""Purpose-built synthetic bidirectional flow generator; no captured traffic."""
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CLASSES = ['Normal Traffic', 'DDoS', 'DoS', 'Brute Force', 'Port Scanning', 'Web Attacks', 'Botnet', 'Infiltration']
SEED = 20261116

def generate():
    rng = np.random.default_rng(SEED)
    # duration, packet rate, response ratio, payload size, SYN propensity
    profiles = [(2,30,1.1,480,.08),(.7,1400,.12,110,.7),(3,700,.2,180,.6),
                (1.5,18,.6,180,.3),(.18,16,.15,80,.75),(2,40,1.4,650,.12),
                (15,12,.7,320,.18),(25,22,2.3,850,.08)]
    records = []
    for label, profile in zip(CLASSES, profiles):
        for _ in range(2000):
            # Shared background behaviours prevent class-specific hard thresholds.
            p = profiles[rng.integers(8)] if rng.random() < .12 else profile
            seconds = np.clip(rng.lognormal(np.log(p[0]),1.05),.003,300)
            rate = rng.lognormal(np.log(p[1]),1.0)
            forward = max(1,int(seconds*rate))
            backward = max(0,int(forward*rng.lognormal(np.log(p[2]),.8)))
            fm = np.clip(rng.lognormal(np.log(p[3]),.65),40,1450)
            bm = np.clip(fm*rng.lognormal(0,.5),40,1450) if backward else 0
            fb,bb = int(forward*fm),int(backward*bm)
            fm,bm = fb/forward,bb/backward if backward else 0
            total=forward+backward
            duration=seconds*1e6
            avg=(fb+bb)/total
            syn=int(rng.binomial(total,min(.95,p[4]*rng.uniform(.4,1.5))))
            active=duration*rng.beta(3,2)
            ports=[80,443,53,22,21,25,3389,8080,445]
            # Every service is possible in every class; service is not a label code.
            port=int(rng.choice(ports)) if rng.random()<.8 else int(rng.integers(1024,65536))
            row=[duration,forward,backward,fb,bb,fm,bm,(fb+bb)/seconds,total/seconds,
                 duration/max(total-1,1),duration/max(total-1,1)*rng.uniform(.2,1.8),syn,
                 int(rng.binomial(total,.75 if p[4]<.3 else .3)),int(rng.binomial(total,.08)),
                 int(rng.binomial(total,.04)),int(rng.binomial(total,.3)),avg,active,duration-active,
                 (avg*rng.uniform(.1,.65))**2,backward/forward,port,int(rng.integers(1024,65536)),
                 total*int(rng.choice([20,32,40])),forward,backward,
                 max(0,min(fm,bm if backward else fm)*rng.uniform(.1,.8)),
                 min(1500,max(fm,bm)*rng.uniform(1,1.3)),label]
            records.append(row)
    columns=['Flow Duration','Total Forward Packets','Total Backward Packets','Total Forward Bytes',
             'Total Backward Bytes','Forward Packet Length Mean','Backward Packet Length Mean','Flow Bytes/s',
             'Flow Packets/s','Flow IAT Mean','Flow IAT Standard Deviation','SYN Flag Count','ACK Flag Count',
             'RST Flag Count','FIN Flag Count','PSH Flag Count','Average Packet Size','Active Mean','Idle Mean',
             'Packet Length Variance','Down/Up Ratio','Destination Port','Source Port','Header Length',
             'Subflow Forward Packets','Subflow Backward Packets','Minimum Packet Length','Maximum Packet Length','Label']
    df=pd.DataFrame(records,columns=columns).sample(frac=1,random_state=SEED).reset_index(drop=True)
    path=ROOT/'datasets'/'threatscope_dataset.csv'
    df.to_csv(path,index=False)
    return path

if __name__=='__main__':
    from ml.dataset_analysis import analyze
    analyze(generate())
