const el = document.getElementById('chart-data');
const labels = JSON.parse(el.dataset.labels);
const passengersData = JSON.parse(el.dataset.passengers);
const loadsData = JSON.parse(el.dataset.loads);

new Chart(document.getElementById('passengersChart'), {
    type: 'bar',
    data: {
        labels: labels,
        datasets: [{
            label: 'Пассажиров в день',
            data: passengersData,
            backgroundColor: 'rgba(198, 93, 46, 0.6)',
            borderColor: 'rgba(198, 93, 46, 1)',
            borderWidth: 1
        }]
    },
    options: {
        responsive: true,
        plugins: { legend: { labels: { color: '#8a5a44' } } },
        scales: {
            y: { ticks: { color: '#8a5a44' } },
            x: { ticks: { color: '#8a5a44' } }
        }
    }
});

new Chart(document.getElementById('loadChart'), {
    type: 'doughnut',
    data: {
        labels: labels,
        datasets: [{
            label: 'Загрузка %',
            data: loadsData,
            backgroundColor: [
                'rgba(198, 93, 46, 0.6)',
                'rgba(76, 140, 90, 0.6)',
                'rgba(217, 154, 43, 0.6)',
                'rgba(192, 57, 43, 0.6)',
                'rgba(138, 90, 68, 0.6)'
            ]
        }]
    },
    options: {
        responsive: true,
        plugins: { legend: { labels: { color: '#8a5a44' } } }
    }
});
