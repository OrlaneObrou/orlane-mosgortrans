const chartEl = document.getElementById('chart-data');
const chartData = JSON.parse(chartEl.textContent);

const stopsEl = document.getElementById('stops-data');
const stopsData = JSON.parse(stopsEl.textContent);

const routeSelect = document.getElementById('form-route');
const stopSelect = document.getElementById('form-stop');

function updateStops() {
    if (!routeSelect || !stopSelect) return;
    const routeId = parseInt(routeSelect.value, 10);
    stopSelect.innerHTML = '';
    stopsData.filter(s => s.route_id === routeId).forEach(s => {
        const opt = document.createElement('option');
        opt.value = s.id;
        opt.textContent = s.name;
        stopSelect.appendChild(opt);
    });
}

if (routeSelect) {
    routeSelect.addEventListener('change', updateStops);
    updateStops();
}

new Chart(document.getElementById('hoursChart'), {
    type: 'bar',
    data: {
        labels: chartData.hours,
        datasets: [
            {
                label: 'Вошло',
                data: chartData.hours_boarded,
                backgroundColor: 'rgba(198, 93, 46, 0.6)'
            },
            {
                label: 'Вышло',
                data: chartData.hours_alighted,
                backgroundColor: 'rgba(76, 140, 90, 0.6)'
            }
        ]
    },
    options: { responsive: true }
});

new Chart(document.getElementById('routesChart'), {
    type: 'bar',
    data: {
        labels: chartData.routes,
        datasets: [{
            label: 'Посадка',
            data: chartData.routes_boarded,
            backgroundColor: 'rgba(198, 93, 46, 0.6)'
        }]
    },
    options: { responsive: true }
});

new Chart(document.getElementById('daysChart'), {
    type: 'line',
    data: {
        labels: chartData.days,
        datasets: [{
            label: 'Посадка по дням',
            data: chartData.days_boarded,
            borderColor: 'rgba(198, 93, 46, 1)',
            backgroundColor: 'rgba(198, 93, 46, 0.2)',
            fill: true,
            tension: 0.3
        }]
    },
    options: { responsive: true }
});
