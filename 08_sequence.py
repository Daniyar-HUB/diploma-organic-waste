import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
plt.rcParams["font.family"]="DejaVu Sans"
A=["Тамақтану\nкәсіпорны","Веб-сервер","Сәйкестендіру\nмодулі","Ережелер\nматрицасы","Фермер\nқожалығы"]; X=[1,3.4,5.8,8.2,10.6]
M=[(0,1,"Лот жариялау (түрі, салмағы, мерзімі)"),(1,2,"recommend_farms(lot)"),(2,3,"compatible_uses(түр, шаруашылық)"),(3,2,"рұқсат етілген бағыттар",1),
 (2,2,"қашықтық, қуат, шұғылдық, рейтинг → score"),(2,1,"ТОП фермерлер тізімі",1),(1,4,"Хабарлама: жаңа лот"),(4,1,"Өтінім (бағыт: мал азығы)"),
 (1,3,"Санитарлық тексеру"),(3,1,"OK",1),(1,0,"Хабарлама: жаңа өтінім"),(0,1,"Келісу + алып кету уақыты"),(1,4,"Тапсырыс келісілді"),
 (4,1,"«Алып кеттім»"),(0,1,"Нақты салмақты растау"),(1,1,"CO₂ және аналитиканы жаңарту")]
H=len(M)*0.6+1.6; fig,ax=plt.subplots(figsize=(13,H)); ax.set_xlim(0,12.2); ax.set_ylim(-H+0.4,0.8); ax.axis("off")
for x,a in zip(X,A):
    ax.add_patch(plt.Rectangle((x-0.9,-0.15),1.8,0.85,fc="#f3faf5",ec="#2f855a",lw=1.4)); ax.text(x,0.27,a,ha="center",va="center",fontsize=10,weight="bold"); ax.plot([x,x],[-0.15,-H+0.5],ls="--",c="#a0aec0",lw=1)
y=-0.7
for m in M:
    a,b,t=m[0],m[1],m[2]; ret=len(m)>3
    if a==b:
        ax.annotate("",xy=(X[a]+0.05,y-0.25),xytext=(X[a]+0.05,y),arrowprops=dict(arrowstyle="->",connectionstyle="bar,fraction=-0.6",color="#2f855a")); ax.text(X[a]+0.7,y-0.12,t,fontsize=8.5,va="center",color="#2f855a")
    else:
        ax.annotate("",xy=(X[b],y),xytext=(X[a],y),arrowprops=dict(arrowstyle="->",color="#4a5568",ls="--" if ret else "-",lw=1.2)); ax.text((X[a]+X[b])/2,y+0.09,t,ha="center",fontsize=8.5)
    y-=0.6
fig.savefig("../08_sequence.png",dpi=150,bbox_inches="tight")
